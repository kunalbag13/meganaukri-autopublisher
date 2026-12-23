set -u
mkdir -p lab_out
case "$1" in
  gem2) pip install -q requests faster-whisper; python tests/reel_lab/audition.py gem2 score 2>&1 | tee lab_out/log.txt ;;
  broll|music) pip install -q requests pillow imageio-ffmpeg; python tests/reel_lab/fetch.py "$1" 2>&1 | tee lab_out/log.txt ;;
esac
