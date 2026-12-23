set -u
mkdir -p lab_out
pip install -q kokoro-onnx soundfile faster-whisper supertonic requests jiwer 2>&1 | tail -3
( python -m venv /tmp/cb && /tmp/cb/bin/pip install -q torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu && /tmp/cb/bin/pip install -q chatterbox-tts "setuptools<81" ) 2>&1 | tail -3
python tests/reel_lab/audition.py gemini kokoro supertonic 2>&1 | tee lab_out/log.txt
timeout 1200 /tmp/cb/bin/python tests/reel_lab/audition.py chatterbox 2>&1 | tail -40 | tee -a lab_out/log.txt
python tests/reel_lab/audition.py score 2>&1 | tee -a lab_out/log.txt
