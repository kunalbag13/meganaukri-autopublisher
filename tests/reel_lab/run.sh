set -u
mkdir -p lab_out
pip install -q -r requirements.txt -r requirements-reel.txt
B=lab_batch_$2.json
python - "$2" <<'P'
import io, json, os, sys, zipfile, requests
H = {"Authorization": "Bearer " + os.environ["GH_TOKEN"]}
r = requests.get("https://api.github.com/repos/kunalbag13/meganaukri-autopublisher/actions/artifacts?name=batch&per_page=6", headers=H).json()["artifacts"]
for a in r:
    if a["created_at"].startswith(sys.argv[1]):
        json.dump(json.loads(zipfile.ZipFile(io.BytesIO(requests.get(a["archive_download_url"], headers=H).content)).read("published_today.json")), open("published_today.json", "w"))
P
[ "$3" = offline ] && export REEL_TTS_MODELS=none
export DRY_RUN=1 FORCE=1 REEL_MODE=$1
python voice_job.py 2>&1 | tee lab_out/log.txt
cp voice_reel.mp4 voice_story.jpg reel_voice.wav lab_out/
