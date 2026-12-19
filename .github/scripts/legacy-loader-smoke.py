"""Drive real FML clients through Mojang quick play and verify backend chat on the chosen transport."""
import argparse
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sys
import subprocess
import time
import zipfile


def load_smoke():
    """Reuse the native installer checks, asset verification and official launcher argument expansion."""
    spec = importlib.util.spec_from_file_location('native', Path(__file__).with_name('native-loader-smoke.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def await_line(process, path, marker, timeout=120, offset=0):
    """Wait for a witness from this invocation or report the child that exited early."""
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        text = path.read_bytes()[offset:].decode('utf-8', errors='replace')
        if marker in text:
            return
        if process.poll() is not None:
            raise RuntimeError(f'Exited before {marker}: {path}\n{text[-4000:]}')
        time.sleep(0.25)
    raise TimeoutError(f'Timed out waiting for {marker}: {path}\n{text[-4000:]}')


@contextlib.contextmanager
def running(command, folder, log, shutdown=None):
    """Collect fixture output and close every owned process, including startup failures."""
    with log.open('wb') as output:
        process = subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            if process.poll() is None:
                if shutdown:
                    process.stdin.write((shutdown + '\n').encode())
                    process.stdin.flush()
                else:
                    process.terminate()
                try:
                    process.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
            process.stdin.close()
            if shutdown and process.returncode != 0:
                raise RuntimeError(f'{log}: process exited {process.returncode}')


def client_args(args, native, folder, lock):
    """Resolve the actual Mojang and loader classpaths for a synthetic multiplayer identity."""
    meta = native.minecraft_metadata(lock['minecraft'])
    assets = args.work_dir / 'assets'
    native.assets(assets, meta)
    with zipfile.ZipFile(args.work_dir / 'installer.jar') as jar:
        profile = json.loads(jar.read('version.json'))
    values = {'classpath': native.client_libraries(folder, meta, profile), 'classpath_separator': os.pathsep,
              'version_name': meta['id'], 'natives_directory': folder / 'natives', 'library_directory': folder / 'libraries',
              'launcher_name': 'TransportTests', 'launcher_version': '1'}
    jvm = native.launcher_arguments(meta['arguments']['jvm'] + profile['arguments']['jvm'], values)
    return ['-Xmx1400m', '-Djava.net.preferIPv4Stack=true', *jvm, profile['mainClass'], *profile['arguments']['game'], '--gameDir', str(folder),
            '--assetsDir', str(assets), '--assetIndex', meta['assetIndex']['id'], '--version', profile['id'],
            '--accessToken', '0', '--username', 'TransportProbe', '--uuid', native.sibling('session-fixture').PLAYER_ID,
            '--userType', 'legacy', '--width', '854', '--height', '480']


def join(args, launch, server, address, name):
    """Prove world entry, a server chat payload and a dimension transition over the selected socket."""
    log = args.work_dir / (name + '-client.log')
    server_log = args.work_dir / 'server.log'
    client = args.work_dir / 'client'
    offset = server_log.stat().st_size
    config = client / 'config'
    config.mkdir(exist_ok=True)
    name_on_disk = 'neoforge-client.toml' if args.loader.startswith('neoforge') else 'forge-client.toml'
    (config / name_on_disk).write_text('[client]\nshowLoadWarnings=false\n')
    (client/'options.txt').write_text('onboardAccessibility:false\nsoundCategory_master:0.0\nrenderDistance:3\n')
    arguments = [*launch, '--quickPlayMultiplayer', address]
    argfile = client / 'quickplay.args'
    argfile.write_text('\n'.join('"' + str(arg).replace('\\', '/').replace('"', '\\"') + '"' for arg in arguments))
    with running([args.java, '@' + str(argfile)], client, log) as player:
        await_line(player, server_log, 'TransportProbe joined the game', offset=offset)
        await_line(player, server_log, 'PASS FML play channel round trip', offset=offset)
        if args.loader == 'forge-mc1.20.1':
            await_line(server, server_log, 'PASS Forge login reply tracking', offset=offset)
            await_line(server, server_log, 'PASS Forge runtime packet ordering registrations')
        if name == 'delayed-spawn':
            await_line(player, log, 'PASS delayed RakNet spawn terrain')
        server.stdin.write(b'gamemode creative TransportProbe\n')
        server.stdin.write(b'execute as TransportProbe in minecraft:overworld run tp @s 0 100 0\n')
        server.stdin.write(b'execute as TransportProbe in minecraft:the_nether run tp @s 0 100 0\n')
        server.stdin.write(b'execute as TransportProbe at @s if dimension minecraft:the_nether run say FML transport witness\n')
        server.stdin.flush()
        await_line(player, log, '[TransportProbe] FML transport witness')
        server.stdin.write(b'kick TransportProbe Transport test complete\n')
        server.stdin.flush()
        await_line(server, server_log, 'TransportProbe left the game', offset=offset)
    return log


def proxy_kit(args, native, folder):
    """Install the published kit layout on loopback using a new modern forwarding secret."""
    proxy = args.work_dir / 'velocity'
    plugins = proxy / 'plugins'
    plugins.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.proxy_bundle) as bundle:
        for item in bundle.namelist():
            if item.startswith('velocity/plugins/') and item.endswith('.jar'):
                (plugins / Path(item).name).write_bytes(bundle.read(item))
            if item.startswith('forge-server/mods/proxy-compatible-forge-') and item.endswith('.jar'):
                (folder / 'mods' / Path(item).name).write_bytes(bundle.read(item))
    secret = secrets.token_urlsafe(32)
    (proxy / 'forwarding.secret').write_text(secret)
    config = folder / 'config'
    config.mkdir(exist_ok=True)
    (config / 'proxy-compatible-forge.toml').write_text(
        '[forwarding]\nenabled=true\nmode="MODERN"\nsecret="' + secret + '"\n[crossStitch]\nenabled=true\n')
    (proxy / 'velocity.toml').write_text(
        'config-version="2.9"\nbind="127.0.0.1:28992"\nonline-mode=false\nforce-key-authentication=false\n'
        'player-info-forwarding-mode="MODERN"\nannounce-forge=true\n[servers]\nbackend="127.0.0.1:28990"\n'
        'try=["backend"]\n[forced-hosts]\n"lobby.example.com"=["backend"]\n"factions.example.com"=["backend"]\n'
        '"minigames.example.com"=["backend"]\n')
    lock = json.loads((Path(__file__).resolve().parents[1] / 'proxy-versions.json').read_text())['velocity']
    native.download(proxy/'velocity.jar', lock['url'], lock['sha512'], 'sha512')
    return proxy


def test_proxy(args, launch, server_command, folder):
    """Exercise the same required Forge mod packet through Velocity over TCP and UDP."""
    native = load_smoke()
    proxy = proxy_kit(args, native, folder)
    proxy_log = args.work_dir / 'velocity.log'
    server_log = args.work_dir / 'server.log'
    command = [args.proxy_java, '-Xmx512m', '-Draknetify.velocity.portOverride=28993', '-jar', 'velocity.jar']
    with running(server_command, folder, server_log, 'stop') as server, running(command, proxy, proxy_log, 'shutdown') as velocity:
        await_line(server, server_log, 'Done (')
        await_line(velocity, proxy_log, 'Done (')
        for address, name in [('127.0.0.1:28992', 'proxy-tcp'), ('raknet;127.0.0.1:28993', 'proxy-raknet')]:
            log = join(args, launch, server, address, name)
            native.check_failures(log)
            if 'Unsupported command argument type' in log.read_text(errors='replace'):
                raise AssertionError('Modded commands were lost through the Forge proxy')
        await_line(velocity, proxy_log, 'TransportProbe logged in via RakNet')


def direct_joins(args, native, launch, server):
    """Require real FML play over TCP, an explicit UDP port and a DNS-only UDP hostname."""
    hosts = args.work_dir / 'client/fixture-hosts'
    hosts.write_text('127.0.0.1 localhost fixture.test target.fixture.test target.fixture.test.\n::1 localhost\n')
    if args.loader == 'forge-mc1.20.1':
        delayed_spawn(args, launch, server)
    native.check_failures(join(args, launch, server, '127.0.0.1:28990', 'tcp'))
    with native.sibling('login-ack-relay').running(28991) as (port, delayed):
        for prefix, name in [('raknet;', 'raknet'), ('raknetl;', 'large')]:
            address = prefix + '127.0.0.1:' + str(port)
            native.check_failures(join(args, launch, server, address, name))
        with native.sibling('service-dns').running(port) as resolver:
            dns = ['-Ddns.server=' + resolver, '-Djdk.net.hosts.file=' + str(hosts), *launch]
            native.check_failures(join(args, dns, server, 'raknet;fixture.test', 'service'))
        assert delayed[0] > 0, 'No server acknowledgements were delayed'


def delayed_spawn(args, launch, server):
    """Join above a surveyed platform while the client deliberately delays just its spawn column."""
    log = args.work_dir / 'server.log'
    offset = log.stat().st_size
    server.stdin.write(b'fill 3 200 3 13 200 13 minecraft:stone\nsetworldspawn 8 201 8\ngamerule spawnRadius 0\n')
    server.stdin.flush()
    await_line(server, log, 'Gamerule spawnRadius is now set to: 0', offset=offset)
    join_args = ['-Draknetify.test.delayedSpawn=true', *launch]
    join(args, join_args, server, 'raknet;127.0.0.1:28991', 'delayed-spawn')


def encrypted_direct(args, native, launch, command, folder):
    """Require real RSA/AES login and FML play while key-response ACKs arrive after server frames."""
    properties = folder / 'server.properties'
    offline = properties.read_text()
    properties.write_text(offline.replace('online-mode=false', 'online-mode=true') + 'enforce-secure-profile=false\n')
    try:
        with native.sibling('session-fixture').SessionAuthority() as authority:
            auth = ['-Dminecraft.api.' + service + '.host=' + authority.origin
                    for service in ['auth', 'account', 'session', 'services']]
            with running([command[0], *auth, *command[1:]], folder, args.work_dir / 'server.log', 'stop') as server:
                await_line(server, args.work_dir / 'server.log', 'Done (')
                direct_joins(args, native, [*auth, *launch], server)
            expected = 5 if args.loader == 'forge-mc1.20.1' else 4
            assert len(authority.sessions) == expected and len(authority.accepted) == expected, 'Missing native encrypted sessions'
    finally:
        properties.write_text(offline)


def occupied_udp(args, native, command, folder, version):
    """Keep TCP status reachable without taking another service's UDP socket."""
    log = args.work_dir / 'occupied-udp.log'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as owner:
        owner.bind(('127.0.0.1', 28991))
        with running(command, folder, log, 'stop') as server:
            await_line(server, log, 'Done (')
            await_line(server, log, 'TCP only')
            metadata = {'name': version, 'protocol_version': {'1.20.1': 763, '1.21.1': 767}[version]}
            native.sibling('server-smoke').check_tcp_when_ready(28990, metadata)
    native.check_failures(log)


def sable_compatibility(args, native, launch, command, folder):
    """Exercise the Sable UDP conflict and preserve the independent listener on split ports."""
    url = 'https://cdn.modrinth.com/data/T9PomCSv/versions/fg9dTRz9/sable-neoforge-1.21.1-2.0.6.jar'
    digest = ('76d293ce751a01cb9c095a3659b0a41e03e005480bc9d76dfdc73ec7c2eabf79'
              '23740c7b077921d42616673c496cd5143569f2085ddcebe174fd91d81e2a04b8')
    jar = native.download(folder / 'mods/sable.jar', url, digest, 'sha512')
    shutil.copy2(jar, args.work_dir / 'client/mods/sable.jar')
    log = args.work_dir / 'server.log'
    log.replace(args.work_dir / 'direct-server.log')
    shared = [arg for arg in command if not arg.startswith('-Draknetify.fabric.portOverride=')]
    with running(shared, folder, log, 'stop') as server:
        await_line(server, log, 'Done (')
        assert 'Server UDP channel active' not in log.read_text(errors='replace')
        native.check_failures(join(args, launch, server, 'raknet;127.0.0.1:28990', 'sable'))
    native.check_failures(log)
    log.replace(args.work_dir / 'sable-server.log')
    with running(command, folder, log, 'stop') as server:
        await_line(server, log, 'Done (')
        await_line(server, log, 'Server UDP channel active')
    native.check_failures(log)


def main():
    """Use distinct TCP and UDP ports so successful quick play cannot be a TCP fallback."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--loader', required=True)
    parser.add_argument('--jar', required=True, type=Path)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--proxy-bundle', type=Path)
    parser.add_argument('--proxy-java', default='java')
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    args.work_dir = args.work_dir.resolve()
    args.jar = args.jar.resolve()
    args.voicechat = False
    native = load_smoke()
    lock = json.loads((Path(__file__).resolve().parents[2] / 'native-loaders.json').read_text())[args.loader]
    folder = native.install(args, lock, 'server')
    client = native.install(args, lock, 'client')
    for side in (folder, client):
        shutil.copy2(args.fixture, side / 'mods/transport-test.jar')
    native.configure_server(folder)
    launch = client_args(args, native, client, lock)
    loader = args.loader.split('-mc')[0]
    group = 'minecraftforge' if loader == 'forge' else 'neoforged'
    platform_args = 'win_args.txt' if sys.platform == 'win32' else 'unix_args.txt'
    argfile = folder / 'libraries/net' / group / loader / lock['version'] / platform_args
    server_log = args.work_dir / 'server.log'
    command = [args.java, '-Xmx1200m', '-Draknetify.fabric.portOverride=28991', '@' + str(argfile), 'nogui']
    occupied_udp(args, native, command, folder, lock["minecraft"])
    encrypted_direct(args, native, launch, command, folder)
    native.check_failures(server_log)
    if args.loader == 'neoforge-mc1.21.1':
        sable_compatibility(args, native, launch, command, folder)
    if args.proxy_bundle:
        server_log.replace(args.work_dir / 'direct-server.log')
        test_proxy(args, launch, command, folder)


if __name__ == '__main__':
    main()
