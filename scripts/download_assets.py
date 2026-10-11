from pathlib import Path

import requests


ASSET_DIR = Path("assets/cards")

# Wikimedia Commons 파일명 -> 로컬 파일명
CARDS = {
    "Hwatu January Hikari.svg": "01-gwang.svg",
    "Hwatu January Tanzaku.svg": "01-tti.svg",

    "Hwatu February Tane.svg": "02-yeol.svg",
    "Hwatu February Tanzaku.svg": "02-tti.svg",

    "Hwatu March Hikari.svg": "03-gwang.svg",
    "Hwatu March Tanzaku.svg": "03-tti.svg",

    "Hwatu April Tane.svg": "04-yeol.svg",
    "Hwatu April Tanzaku.svg": "04-tti.svg",

    "Hwatu May Tane.svg": "05-yeol.svg",
    "Hwatu May Tanzaku.svg": "05-tti.svg",

    "Hwatu June Tane.svg": "06-yeol.svg",
    "Hwatu June Tanzaku.svg": "06-tti.svg",

    "Hwatu July Tane.svg": "07-yeol.svg",
    "Hwatu July Tanzaku.svg": "07-tti.svg",

    "Hwatu August Hikari.svg": "08-gwang.svg",
    "Hwatu August Tane.svg": "08-yeol.svg",

    "Hwatu September Tane.svg": "09-yeol.svg",
    "Hwatu September Tanzaku.svg": "09-tti.svg",

    "Hwatu October Tane.svg": "10-yeol.svg",
    "Hwatu October Tanzaku.svg": "10-tti.svg",
}


def download_card(session: requests.Session, commons_name: str, local_name: str):
    # Special:Redirect/file 을 쓰면 Commons가 실제 SVG 원본 주소로 보내줌.
    filename = requests.utils.quote(commons_name.replace(" ", "_"))
    url = f"https://commons.wikimedia.org/wiki/Special:Redirect/file/{filename}"

    output_path = ASSET_DIR / local_name

    response = session.get(url, timeout=30)
    response.raise_for_status()

    if "<svg" not in response.text[:1000].lower():
        raise RuntimeError(
            f"{commons_name}: SVG가 아닌 응답을 받았습니다 "
            f"(content-type={response.headers.get('content-type')})"
        )

    output_path.write_bytes(response.content)

    print(
        f"[OK] {commons_name} "
        f"-> {output_path} ({len(response.content):,} bytes)"
    )


def main():
    ASSET_DIR.mkdir(parents=True, exist_ok=True)

    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "SeotdaWebGame/0.1 (asset downloader)"
        })

        for commons_name, local_name in CARDS.items():
            try:
                download_card(session, commons_name, local_name)
            except requests.RequestException as e:
                print(f"[FAIL] {commons_name}: {e}")
            except RuntimeError as e:
                print(f"[FAIL] {e}")


if __name__ == "__main__":
    main()