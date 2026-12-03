"""Device-wide GPU telemetry for a bounded native review, outside the measured app."""
import json
import plistlib
import shutil
import statistics
import subprocess
import sys
import time


def apple_gpu():
    raw = subprocess.check_output(['/usr/sbin/ioreg', '-a', '-r', '-c', 'IOAccelerator',
                                   '-d', '1'], timeout=3)
    for node in plistlib.loads(raw):
        counters = node.get('PerformanceStatistics', {})
        value = counters.get('Device Utilization %')
        if isinstance(value, (int, float)):
            return float(value)
    raise ValueError('IOAccelerator exposes no device utilisation counter on this display')


def nvidia_gpu():
    raw = subprocess.check_output(['nvidia-smi', '--query-gpu=utilization.gpu',
                                   '--format=csv,noheader,nounits', '--id=0'],
                                  text=True, timeout=3)
    return float(raw.strip())


def sample(seconds):
    if sys.platform == 'darwin':
        label, read = 'IOAccelerator device utilisation', apple_gpu
    elif sys.platform == 'win32' and shutil.which('nvidia-smi'):
        label, read = 'NVIDIA device 0 utilisation', nvidia_gpu
    else:
        return {'status': 'unavailable', 'reason': 'No supported device counter on this adapter'}
    start = time.monotonic()
    result = []
    try:
        # Keep the driver sampling well inside the board's measured idle interval.
        for i in range(max(1, seconds-1)):
            time.sleep(max(0, start + i + .25 - time.monotonic()))
            value = read()
            if not 0 <= value <= 100:
                raise ValueError('Invalid device utilisation reading')
            result.append(value)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {'status': 'unavailable', 'source': label, 'reason': str(exc)}
    return {'status': 'measured', 'source': label, 'scope': 'whole GPU, including other applications',
            'samples_percent': result, 'median_percent': statistics.median(result)}


if __name__ == '__main__':
    print(json.dumps(sample(int(sys.argv[1]))))
