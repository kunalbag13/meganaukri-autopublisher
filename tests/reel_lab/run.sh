set -u
mkdir -p lab_out
pip install -q requests numpy imageio-ffmpeg
if [ "$1" = score ]; then pip install -q faster-whisper; git fetch -q origin lab-reels && git worktree add -q prev FETCH_HEAD; fi
python tests/reel_lab/lab2.py "$1" 2>&1 | tee lab_out/log.txt
rm -rf prev
