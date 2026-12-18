"""Isolated Linux fixture: metadata nodes must not consume live slots."""
from pathlib import Path
import subprocess
import tempfile

source = Path(__file__).resolve().parents[2] / 'prepare_feeders.sh'
with tempfile.TemporaryDirectory(prefix='aries-feeder-test-') as tmp:
    root = Path(tmp)
    (root / 'prepare_feeders.sh').write_text(source.read_text())
    assets = root / 'backend_vision/assets/video'
    assets.mkdir(parents=True)
    for category, count in [('booth', 8), ('lounge', 11), ('public', 14), ('office', 7)]:
        for index in range(1, count + 1):
            (assets / f'{category}_{index:02}.mp4').touch()
    fixtures = '''
compgen() { printf '%s\n' /dev/video0 /dev/video1 /dev/video2 /dev/video3; }
readlink() { case "$2" in *video0*|*video1*) echo /sys/camera-a;; *) echo /sys/camera-b;; esac; }
ffmpeg() { case " $* " in *' /dev/video0 '*|*' /dev/video2 '*) return 0;; *) return 1;; esac; }
timeout() { shift; "$@"; }
export -f compgen readlink ffmpeg timeout
bash "$1"
'''
    subprocess.run(['bash', '-c', fixtures, 'test', str(root / 'prepare_feeders.sh')], check=True)
    config = (root / 'backend_vision/assets/config/FeederSetting_MLA100.yaml').read_text()
    assert config.count('feeder_type: CAMERA') == 2, config
    assert 'src_path: 0\n' in config and 'src_path: 2\n' in config
    assert config.count('feeder_type: VIDEO') == 38
    fixtures = fixtures.replace("*' /dev/video0 '*|*' /dev/video2 '*) return 0", "*' /dev/absent '*) return 0")
    subprocess.run(['bash', '-c', fixtures, 'test', str(root / 'prepare_feeders.sh')], check=True)
    config = (root / 'backend_vision/assets/config/FeederSetting_MLA100.yaml').read_text()
    assert config.count('feeder_type: VIDEO') == 40
print('capture/metadata deduplication and unreadable-camera fallback passed')
