"""
One-time "Start Here" post for every channel (+ pin it).
Run from GitHub: Actions -> "Start Here post" -> Run workflow.  (Or push tests/start_here_go.txt)
Text + card come from content/start_here.md. Card illustration: content/cards/raw/start-here.jpg
"""
import json
import os
import re
import sys
import time

from night_post import (CARD_PATH, GAP_SECONDS, HERE, chat_ids, load_state, render_body, save_state, tg,
                        upload_media, utf16_len)


def main():
    raw = open(os.path.join(HERE, "content", "start_here.md"), encoding="utf-8").read()
    fields = dict(re.findall(r"^([a-z_]+):\s*(.+)$", raw.split("\n\n", 1)[0], re.M))
    text = render_body(raw.split("\n\n", 1)[1].strip())
    from card_maker import make
    photo = make(os.path.join(HERE, "content", "cards", "raw", "start-here.jpg"), CARD_PATH, "MegaNaukri",
                 fields["hook"], fields.get("card_sub", ""), fields.get("card_tag", ""), fields.get("card_box", ""),
                 fields.get("card_points", "").split("|"))
    st = load_state()
    url = upload_media(photo, "start-here", st)
    save_state(st)
    ok_n, notes = 0, []
    for i, cid in enumerate(chat_ids()):
        if i:
            time.sleep(GAP_SECONDS)
        if url:
            ok, res = tg("sendMessage", chat_id=cid, text=text, link_preview_options=json.dumps(
                {"url": url, "prefer_large_media": True, "show_above_text": True}))
        else:
            with open(photo, "rb") as f:
                ok, res = tg("sendPhoto", chat_id=cid, caption=text[:1024], files={"photo": f})
        if not ok:
            notes.append(f"{cid}: send failed {res}")
            continue
        ok_n += 1
        link = f"https://t.me/{cid.lstrip('@')}/{res['message_id']}" if str(cid).startswith("@") else f"{cid} #{res['message_id']}"
        if os.environ.get("PIN", "0") == "1":
            pinned, pres = tg("pinChatMessage", chat_id=cid, message_id=res["message_id"], disable_notification=True)
            print(f"[SENT] {link} | pinned: {pinned}" + ("" if pinned else f" ({pres})"))
        else:
            print(f"[SENT] {link}")
    print(f"\nSent to {ok_n} channels. Problems: {len(notes)}")
    for n in notes:
        print("-", n)
    if ok_n == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
