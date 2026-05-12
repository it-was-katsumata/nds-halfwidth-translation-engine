"""Shorten dialog lines that overflow 3 lines at width=38 in translated_clean.tsv."""
from pathlib import Path

ROOT = Path(r"C:\ds_translation_patch")
CLEAN_TSV = ROOT / "translation_data" / "translated_clean.tsv"
MAX_WIDTH = 38
MAX_LINES = 3
MAX_CHARS = MAX_WIDTH * MAX_LINES  # 114

SHORTENED = {
    "0x0207670a": "Did everyone stop and watch? Did they get into the live? I want to ask every person here.",
    "0x020767da": "Did everyone stop and watch? Did they get into the live? I want to ask every person here.",
    "0x02076866": "The magazine came out and many readers read my BLAST article. Working with them filled me with deep satisfaction.",
    "0x020768fe": "Will readers feel more drawn to BLAST after my article? Will they want to see a live show?",
    "0x02076996": "The magazine came out and many readers read my TRAPNEST article. Working with them filled me with satisfaction.",
    "0x02076a2e": "Will readers feel more drawn to TRAPNEST after my article? Will they want to see a live show?",
    "0x020774a9": "Original Story: Ai Yazawa / Shueisha Cookie Serial / Osaki: Mayumi Park / Komatsu: KAORI",
    "0x02077581": "Shin: A.Ishida, Reira: A.Hirano Junko: K.Honda, Naoki: J.Katsu Theme: LUCY, ANNA TSUCHIYA",
    "0x02077661": "Planning: Shinji Morimitsu, Satoru Shige, Naoko Ozaki / Supervision: Ai Yazawa Manga Production Office",
    "0x020776e5": "Shino Honma / Mukoyuki Fumokawa / Tatsuya Nakano / Daisaku Yashiro / Kotaro Masamoto / Takahiro Wakuda",
    "0x02077781": "Risa Kaneda / Sound: Reion Co. / Tetsushi Takahashi / Software Check: Pole To Win Co.",
    "0x0207780d": "Package Design: Yuko Ishii, Keiko Komedo / Promotion: T. Tanigaki, N. Umemura / Shueisha Rights Div.",
    "0x020778a1": "Nippon TV Network / Nippon TV Music / Nelke Planning / Creek & River / Exec Producer: Hideki Hayakawa",
    "0x02089d8c": "When you can't bear to be apart from the one you love, where would you take them?",
    "0x0208f2d4": "Leave it to me. But don't just focus on young girls' clothes. Study different ages and men's wear too.",
    "0x02090d66": "Our editorial dept. has a project at Mt. Yamana. Would you be interested in joining?",
    "0x020915dc": "The restaurant design was well received. I'm thinking of doing a special feature on it.",
    "0x02091a92": "Hey, is your design going well? The presentation's coming up, so finish it in time.",
    "0x020924b1": "Your outfit for the 1X is gorgeous! Being in charge of fashion, you must be picky, right?",
    "0x020951b0": "Actually, I need someone who knows photography. It'd be really rewarding, so think about it.",
    "0x0209576e": "I wanted to see your work at iJ. You're amazing, completely done up in punk hair and makeup.",
    "0x02097101": "You were so knowledgeable, it became quite a deep conversation. Think the article will be good?",
    "0x02098935": "Font rendering was a success, so I'm entrusting this to you again. Take care of it today too.",
    "0x020a4be4": "Oh, thank you! That new song lyric I mentioned, I finally finished the first part!",
    "0x020a5b58": "Sit down and wait a sec. I'll make coffee. ...Thanks. Your room is really nice. So relaxing.",
    "0x020a9c95": "I can't believe I forgot! I haven't given you my number and email, have I?",
    "0x020bfec0": "What's TRAPNEST's image this time? We're winning with sound. Do hair and makeup to match, okay.",
    "0x020c0014": "Because of the movie? Well then, I'll do the live in military cosplay, okay?",
    "0x020c49b8": "Wednesdays I grab something at the convenience store, then a family restaurant for lunch.",
    "0x020c4b23": "I practice at the studio on Wednesdays. If I skip, Nana and the others get mad at me.",
    "0x020c4d36": "Mondays I stop by the drugstore. Don't go buying manga at the convenience store at noon.",
    "0x020cf99d": "Don't push yourself. It's normal to be scared. With this hairstyle and shades, I mean.",
    "0x020d1101": "Really? I'm looking forward to seeing what hairstyles everyone ends up with.",
    "0x020d24ea": "Seriously? The fans would be amazed, so it might be fun once in a while.",
    "0x020dc12a": "This is sudden, but... would you join TRAPNEST as a guest for their live?",
    "0x020dc328": "Hachi, you've been doing great work lately. The word around town is good too.",
}


def wrap_count(text: str) -> int:
    lines = []
    pos = 0
    while pos < len(text):
        if len(text) - pos <= MAX_WIDTH:
            lines.append(text[pos:])
            pos = len(text)
        else:
            end = pos + MAX_WIDTH
            k = text.rfind(" ", pos, end + 1)
            if k <= pos:
                lines.append(text[pos:end])
                pos = end
            else:
                lines.append(text[pos:k])
                pos = k + 1
    return len(lines)


def main():
    # Verify all shortened versions fit
    for va, text in SHORTENED.items():
        n = wrap_count(text)
        if n > MAX_LINES:
            print(f"WARNING: {va} still overflows ({n} lines, {len(text)} chars): {text}")

    lines = CLEAN_TSV.read_text(encoding="utf-8").splitlines()
    hdr = lines[0].split("\t")
    va_idx = hdr.index("ram_va")
    en_idx = hdr.index("english")

    updated = 0
    for i in range(1, len(lines)):
        parts = lines[i].split("\t")
        if len(parts) <= en_idx:
            continue
        va = parts[va_idx]
        if va in SHORTENED:
            parts[en_idx] = SHORTENED[va]
            lines[i] = "\t".join(parts)
            updated += 1

    CLEAN_TSV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Updated {updated} / {len(SHORTENED)} lines in {CLEAN_TSV.name}")


if __name__ == "__main__":
    main()
