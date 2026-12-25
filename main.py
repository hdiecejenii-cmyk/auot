import os
import json
import math
import random
import subprocess
import requests
import google.generativeai as genai
from PIL import Image, ImageDraw
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
YOUTUBE_REFRESH_TOKEN = os.environ["YOUTUBE_REFRESH_TOKEN"]
YOUTUBE_CLIENT_ID = os.environ["YOUTUBE_CLIENT_ID"]
YOUTUBE_CLIENT_SECRET = os.environ["YOUTUBE_CLIENT_SECRET"]

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

def escape_drawtext(s):
    return (
        s.replace("\\", "\\\\")
         .replace(":", "\\:")
         .replace("'", "\\'")
         .replace("%", "\\%")
    )

def wrap_jp(s, n=10):
    return "\n".join(s[i:i+n] for i in range(0, len(s), n))

def fetch_image(query, out_path, fallback_query="shocked"):
    for q in [query, fallback_query]:
        params = {
            "key": PIXABAY_API_KEY,
            "q": q,
            "image_type": "photo",
            "per_page": 5,
            "safesearch": "true",
        }
        res = requests.get("https://pixabay.com/api/", params=params, timeout=30)
        res.raise_for_status()
        hits = res.json().get("hits", [])
        if hits:
            hit = random.choice(hits)
            url = hit.get("largeImageURL") or hit["webformatURL"]
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(r.content)
            return
    raise RuntimeError("画像が見つからない: " + query)

def draw_wave_illusion():
    W, H = 1080, 960
    img = Image.new("RGB", (W, H), (128, 128, 128))
    draw = ImageDraw.Draw(img)
    xs = [120, 290, 460, 620, 790, 960]
    for x in xs:
        pts = []
        for y in range(100, 860, 8):
            nx = x + int(40 * math.sin((y - 100) * 0.045))
            pts.append((nx, y))
        draw.line(pts, fill=(255, 255, 255), width=8)
    for x in xs:
        draw.ellipse((x-22, 160, x+22, 204), fill=(255, 0, 0))
    cx, cy = W//2, H//2
    draw.line((cx-35, cy-35, cx+35, cy+35), fill=(255, 220, 0), width=10)
    draw.line((cx-35, cy+35, cx+35, cy-35), fill=(255, 220, 0), width=10)
    img.save("illusion.png")
    return "赤い点は動いていないのに、波線のせいで動いて見える錯視"

def draw_parallel_illusion():
    W, H = 1080, 960
    img = Image.new("RGB", (W, H), (40, 40, 40))
    draw = ImageDraw.Draw(img)
    for y in range(0, H, 40):
        for x in range(0, W, 40):
            if ((x // 40) + (y // 40)) % 2 == 0:
                draw.rectangle((x, y, x+40, y+40), fill=(90, 90, 90))
    for y in range(120, 860, 140):
        draw.line((80, y, W-80, y), fill=(255, 255, 255), width=12)
    img.save("illusion.png")
    return "白い直線は全部平行なのに、背景の市松模様のせいで斜めに見える錯視"

def draw_circle_illusion():
    W, H = 1080, 960
    img = Image.new("RGB", (W, H), (230, 230, 230))
    draw = ImageDraw.Draw(img)
    cx, cy = W//2, H//2
    for angle in range(0, 360, 10):
        rad = math.radians(angle)
        x1 = cx + 350 * math.cos(rad)
        y1 = cy + 350 * math.sin(rad)
        draw.line((cx, cy, x1, y1), fill=(80, 80, 80), width=3)
    draw.ellipse((cx-180, cy-180, cx+180, cy+180), fill=(230, 230, 230), outline=(0, 0, 0), width=10)
    draw.ellipse((cx-90, cy-90, cx+90, cy+90), fill=(255, 200, 0))
    img.save("illusion.png")
    return "中央の丸は正円なのに、放射線のせいで歪んで見える錯視"

def draw_stripe_illusion():
    W, H = 1080, 960
    img = Image.new("RGB", (W, H), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    for x in range(0, W, 80):
        draw.rectangle((x, 0, x+40, H), fill=(255, 255, 255))
    draw.rectangle((0, H//2-20, W, H//2+20), fill=(200, 0, 0))
    img.save("illusion.png")
    return "赤い横棒は真っ直ぐなのに、縞模様のせいで曲がって見える錯視"

def make_illusion_and_desc(kind):
    if kind == 0:
        return draw_wave_illusion()
    elif kind == 1:
        return draw_parallel_illusion()
    elif kind == 2:
        return draw_circle_illusion()
    else:
        return draw_stripe_illusion()

def generate_texts(illusion_desc):
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-3.5-flash-lite")
    prompt = f"""
錯視ショート動画用のテキストを作って。
錯視の内容: {illusion_desc}

以下のJSONだけを出力して。前後に文章は書かない。
{{
  "top_text": "視聴者への問いかけ（15文字以内）",
  "bottom_text": "錯覚にだまされた時のオチ（15文字以内）",
  "bottom_query": "下のオチ画像をPixabayで探す英語クエリ（1〜2語）"
}}
"""
    res = model.generate_content(prompt)
    text = res.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(text)

def make_video(img_illusion, img_bottom, top_text, bottom_text, out_path):
    top_wrapped = escape_drawtext(wrap_jp(top_text, 10))
    bottom_wrapped = escape_drawtext(wrap_jp(bottom_text, 10))

    filter_complex = (
        "[0:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[img1];"
        "color=c=0x111111:s=1080x160[topbar];"
        f"[topbar]drawtext=fontfile={FONT_PATH}:"
        f"text='{top_wrapped}':"
        "fontcolor=white:fontsize=52:"
        "x=(w-text_w)/2:y=(h-text_h)/2[toptext];"
        "[img1][toptext]overlay=0:0[top1];"

        "[1:v]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[img2];"
        "color=c=black:s=1080x160[botbar];"
        f"[botbar]drawtext=fontfile={FONT_PATH}:"
        f"text='{bottom_wrapped}':"
        "fontcolor=white:fontsize=56:"
        "x=(w-text_w)/2:y=(h-text_h)/2[bottext];"
        "[img2][bottext]overlay=0:0[bot1];"

        "[top1][bot1]vstack=inputs=2[out]"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", img_illusion,
        "-i", img_bottom,
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-frames:v", "1",
        out_path,
    ]
    subprocess.run(cmd, check=True)

    # 画像を5秒の動画にする
    subprocess.run([
        "ffmpeg", "-y",
        "-loop", "1", "-i", out_path,
        "-t", "5",
        "-vf", "scale=1080:1920",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "short.mp4"
    ], check=True)

def upload_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=YOUTUBE_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=YOUTUBE_CLIENT_ID,
        client_secret=YOUTUBE_CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )
    response = request.execute()
    return response["id"]

def main():
    kind = random.randint(0, 3)
    desc = make_illusion_and_desc(kind)
    texts = generate_texts(desc)

    fetch_image(texts["bottom_query"], "bottom.jpg")

    out_path = "out.png"
    make_video(
        "illusion.png",
        "bottom.jpg",
        texts["top_text"],
        texts["bottom_text"],
        out_path,
    )

    title = texts["top_text"][:80]
    description = texts["bottom_text"]
    video_id = upload_youtube("short.mp4", title, description)
    print("投稿完了: https://youtu.be/" + video_id)

if __name__ == "__main__":
    main()
