import discord
from PIL import Image, ImageDraw, ImageFont
from keep_alive import keep_alive
import os
import io
import base64
import re
from collections import Counter

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

CARDS_DIR = "./cards"  # カード画像を保存しているフォルダ

def decode_kcg_code(kcg_code: str) -> list:
    """KCG-から始まる非公式コードをカードIDのリストにデコードする"""
    clean_code = kcg_code.strip()
    if "KCG-" in clean_code:
        # KCG- 以前の余計なテキストを取り除く
        clean_code = clean_code[clean_code.find("KCG-") + 4:]
    
    try:
        missing_padding = len(clean_code) % 4
        if missing_padding:
            clean_code += '=' * (4 - missing_padding)
            
        decoded_bytes = base64.b64decode(clean_code)
        deck_text = decoded_bytes.decode('utf-8')
        return [cid.strip() for cid in deck_text.split("/") if cid.strip()]
    except Exception as e:
        raise ValueError(f"KCGコードの解読に失敗しました: {e}")

def generate_official_like_image(card_ids: list, card_counts: Counter, unique_card_ids: list, original_code: str) -> io.BytesIO:
    """公式HP風のベージュ背景・額縁が入ったデッキ画像を生成する"""
    card_w, card_h = 135, 185  # カードサイズ
    number_area_h = 35         # 数字枠の高さ
    
    gap_x = 10  # 横の隙間
    gap_y = 15  # 縦の隙間
    
    slot_h = card_h + number_area_h + gap_y

    max_cols = 10
    total_unique_cards = len(unique_card_ids)
    rows = (total_unique_cards + max_cols - 1) // max_cols

    top_margin = 60
    side_margin = 60
    bottom_margin = 60

    canvas_w = (card_w * max_cols) + (gap_x * (max_cols - 1)) + (side_margin * 2)
    canvas_h = top_margin + (slot_h * rows) - gap_y + bottom_margin

    deck_canvas = Image.new("RGB", (canvas_w, canvas_h), (250, 247, 240))
    draw = ImageDraw.Draw(deck_canvas)

    border_offset = 20
    draw.rectangle(
        [border_offset, border_offset, canvas_w - border_offset, canvas_h - border_offset],
        outline=(205, 190, 170), width=2
    )
    draw.rectangle(
        [border_offset + 6, border_offset + 6, canvas_w - (border_offset + 6), canvas_h - (border_offset + 6)],
        outline=(225, 215, 200), width=1
    )

    def get_font(size, is_bold=False):
        if is_bold:
            font_names = ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "msmeiryo.ttc", "msgothic.ttc", "arialbd.ttf"]
        else:
            font_names = ["DejaVuSans.ttf", "LiberationSans.ttf", "msmeiryo.ttc", "msgothic.ttc", "arial.ttf"]
        for name in font_names:
            try:
                return ImageFont.truetype(name, size)
            except IOError:
                continue
        return ImageFont.load_default()

    font_num = get_font(28, is_bold=True)
    
    for index, card_id in enumerate(unique_card_ids):
        col = index % max_cols
        row = index // max_cols
        
        x = side_margin + (col * (card_w + gap_x))
        y = top_margin + (row * slot_h)

        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        card_path = os.path.join(BASE_DIR, f"{card_id}.png")
        
        if os.path.exists(card_path):
            with Image.open(card_path) as card_img:
                card_img = card_img.resize((card_w, card_h), Image.Resampling.LANCZOS)
                deck_canvas.paste(card_img, (x, y))
        else:
            error_box = Image.new("RGB", (card_w, card_h), (115, 105, 95))
            deck_canvas.paste(error_box, (x, y))

        num_box_y = y + card_h + 6
        box_padding = 10
        box_x1 = x + box_padding
        box_x2 = x + card_w - box_padding
        box_y1 = num_box_y
        box_y2 = num_box_y + number_area_h
        
        draw.rectangle([box_x1, box_y1, box_x2, box_y2], fill=(255, 255, 255), outline=(220, 210, 195))
        
        count_text = str(card_counts[card_id])
        text_w = draw.textlength(count_text, font=font_num)
        
        text_x = box_x1 + ((box_x2 - box_x1) - text_w) // 2
        text_y = box_y1 + ((box_y2 - box_y1) - 32) // 2 - 2

        draw.text((text_x, text_y), count_text, fill=(60, 55, 50), font=font_num)

    font_code = get_font(20, is_bold=False)
    footer_text = "- KAMITSUBAKI CARD GAME -"
    f_box = draw.textbbox((0, 0), footer_text, font=font_code)
    footer_w = f_box[2] - f_box[0]
    draw.text(((canvas_w - footer_w) // 2, canvas_h - 45), footer_text, fill=(180, 170, 155), font=font_code)

    img_binary = io.BytesIO()
    deck_canvas.save(img_binary, format="JPEG", quality=90)
    img_binary.seek(0)
    return img_binary

@client.event
async def on_ready():
    print(f"Logged in as {client.user.name}")

@client.event
async def on_message(message):
    # ★自分（Bot自身）の発言のみを除外（他のBotのメッセージには反応する）
    if message.author == client.user:
        return

    content = message.content.strip()
    clean_content = content.replace("\n", "").replace(" ", "")
    
    card_ids = []
    is_deck_code = False

    # 1. 「KCG-」から始まるコードを自動検知
    if "KCG-" in clean_content:
        is_deck_code = True
        try:
            card_ids = decode_kcg_code(clean_content)
        except Exception as e:
            print(f"デコードエラー: {e}")
            return

    # 2. 「AA-01/exA-1」のようなスラッシュ区切りを自動検知
    elif "/" in clean_content:
        # スラッシュで区切ったリストを作成
        raw_ids = [cid.strip() for cid in content.split("/") if cid.strip()]
        
        # 先頭の要素から「!deck」や「deck」などのプレフィックス/コマンド単語を除去
        if raw_ids:
            # '!deck', '!deck:', 'deck' などを整形
            raw_ids[0] = re.sub(r"^[!！/]?deck[:：\s]*", "", raw_ids[0], flags=re.IGNORECASE).strip()
            
        # 空要素を除外
        potential_ids = [cid for cid in raw_ids if cid]
        
        # カードID（英数字や一部記号のみで構成される文字列）が3枚以上並んでいれば判定を通す
        if len(potential_ids) >= 3 and all(re.match(r"^[A-Za-z0-9\-\?\!]+$", cid) for cid in potential_ids):
            is_deck_code = True
            card_ids = potential_ids

    # デッキコード判定成功時の処理
    if is_deck_code and card_ids:
        try:
            await message.add_reaction("⏳")
        except discord.errors.Forbidden:
            pass

        try:
            card_counts = Counter(card_ids)
            unique_card_ids = list(card_counts.keys())

            img_data = generate_official_like_image(card_ids, card_counts, unique_card_ids, content)
            
            response_text = f"デッキコードを検出しました！（計 {len(card_ids)} 枚）"
            
            file = discord.File(fp=img_data, filename="kamitsubaki_deck.jpg")
            await message.reply(content=response_text, file=file)
            
        except Exception as e:
            await message.channel.send(f"画像の生成に失敗しました。: {e}")
            
        finally:
            try:
                await message.remove_reaction("⏳", client.user)
            except discord.errors.Forbidden:
                pass

keep_alive()
client.run(os.getenv('DISCORD_BOT_TOKEN'))
