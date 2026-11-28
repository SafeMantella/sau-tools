#!/usr/bin/env python3
"""sau-yt: posta vídeo no YouTube pelo Studio, com perfil persistente (padrão do reddit-answers).
  sau-yt login                                  1x: loga na janela, fecha sozinha ao chegar no Studio
  sau-yt upload --file v.mp4 --title T [--desc D] [--visibility private|unlisted|public] [--dry-run] [--show]
Última linha do stdout = URL do vídeo. Sai com erro se a publicação não for confirmada."""
import argparse
import datetime
import pathlib
import re
import sys

from patchright.sync_api import sync_playwright

PROFILE = pathlib.Path(__file__).parent / ".profile"  # gitignored
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()
RADIO = {"public": "PUBLIC", "unlisted": "UNLISTED", "private": "PRIVATE"}


def upload_done(label):  # "Fazendo upload... 76%" -> ainda subindo; sem % -> subiu (processando/verificando)
    return bool(label) and "%" not in label


def parser():
    p = argparse.ArgumentParser(prog="sau-yt")
    s = p.add_subparsers(dest="action", required=True)
    s.add_parser("login")
    u = s.add_parser("upload")
    u.add_argument("--file", required=True, type=pathlib.Path)
    u.add_argument("--title", required=True)
    u.add_argument("--desc", default="")
    u.add_argument("--visibility", choices=RADIO, default="private")  # padrão privado: público só se pedir
    u.add_argument("--schedule", help='agenda: "AAAA-MM-DD HH:MM" (substitui --visibility)')
    u.add_argument("--dry-run", action="store_true", help="vai até a tela de visibilidade e não publica")
    u.add_argument("--show", action="store_true", help="janela na tela (padrão: fora da tela)")
    return p


def ctx(p, show):
    return p.chromium.launch_persistent_context(
        str(PROFILE), channel="chrome", headless=False, viewport={"width": 1280, "height": 900},
        args=[] if show else ["--window-position=-3000,-3000"])


def login():
    with sync_playwright() as p:
        c = ctx(p, True)
        pg = c.pages[0] if c.pages else c.new_page()
        pg.goto("https://studio.youtube.com")
        pg.wait_for_url("**/channel/**", timeout=600_000)
        pg.wait_for_timeout(2000)
        c.close()
    print("sessão salva em", PROFILE)


def upload(a):
    if not a.file.is_file():
        sys.exit(f"ERRO: arquivo não existe: {a.file}")
    with sync_playwright() as p:
        c = ctx(p, a.show)
        pg = c.pages[0] if c.pages else c.new_page()
        pg.set_default_timeout(60_000)
        pg.goto("https://www.youtube.com/upload")
        if "accounts.google.com" in pg.url:
            sys.exit("ERRO: sessão expirada, rode: sau-yt login")
        pg.locator('input[type="file"]').first.set_input_files(str(a.file.resolve()))
        pg.locator("#title-textarea #textbox").fill(a.title[:100], timeout=120_000)
        if a.desc:
            pg.locator("#description-textarea #textbox").fill(a.desc)
        pg.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").click()
        for _ in range(3):  # detalhes -> elementos -> verificações -> visibilidade
            pg.locator("#next-button").click()
        if a.schedule:  # "AAAA-MM-DD HH:MM" no fuso do Studio; a UI está em pt-BR ("14 de nov. de 2026")
            dt = datetime.datetime.strptime(a.schedule, "%Y-%m-%d %H:%M")
            pg.locator("#second-container-expand-button").click()
            pg.locator("#datepicker-trigger").click()
            box = pg.locator("ytcp-date-picker input").first
            box.fill(f"{dt.day} de {MESES[dt.month - 1]}. de {dt.year}")
            box.press("Enter")
            tbox = pg.locator("#time-of-day-container input").first
            tbox.fill(dt.strftime("%H:%M"))
            tbox.press("Enter")
            pg.mouse.click(300, 78)  # fecha a lista de horários/calendário: o backdrop cobre o botão de salvar
        else:
            pg.locator(f"tp-yt-paper-radio-button[name='{RADIO[a.visibility]}']").click()
        # publicar com o upload pela metade corta o envio: espera o rótulo de progresso perder o "%"
        for _ in range(1440):  # ponytail: teto de 2 h (long form 4K de ~4 GB)
            label = pg.locator(".progress-label").first
            if label.count() and upload_done(label.inner_text().strip()):
                break
            pg.wait_for_timeout(5000)
        else:
            sys.exit("ERRO: upload não terminou em 2 h")
        if a.dry_run:
            shot = PROFILE.parent / "dry-run.png"
            pg.screenshot(path=str(shot))
            c.close()
            print(f"dry-run ok (nada publicado), print em {shot}")
            return
        pg.screenshot(path=str(PROFILE.parent / "pre-done.png"))
        # agendando, UM clique só: o 1º já programa (o aviso de verificação deixa o diálogo aberto) e reclicar duplicava o vídeo
        for _ in range(1 if a.schedule else 4):  # a lista de sugestões de #hashtag pode engolir o 1º clique: reclica até o diálogo fechar
            pg.locator("#done-button").click(timeout=300_000)  # click espera o botão habilitar
            pg.wait_for_timeout(2500)
            pg.screenshot(path=str(PROFILE.parent / "post-click.png"))
            try:  # aviso "Ainda estamos verificando seu conteúdo" (verificação de direitos em andamento): Ok e segue
                pg.get_by_text(re.compile(r"^\s*ok\s*$", re.I)).first.click(timeout=5000)
            except Exception:
                pass
            try:
                pg.locator("ytcp-uploads-dialog").wait_for(state="detached", timeout=20_000)
                break
            except Exception:
                pass
        # publicado = o diálogo de upload fecha e o vídeo (com o título) entra na lista do canal.
        # (o "Link do vídeo" do painel existe antes de publicar, e o diálogo final varia: "processando" x "publicado")
        base, url = pg.url.split("/videos")[0], None
        for tab, fmt in (("short", "https://youtube.com/shorts/{}"), ("upload", "https://youtube.com/watch?v={}")):
            try:  # Short fica na aba "Shorts", long form na aba "Vídeos" (/videos/upload)
                pg.goto(f"{base}/videos/{tab}")
                row = pg.locator("ytcp-video-row", has_text=a.title[:30]).first
                row.wait_for(timeout=60_000)
                vid = row.locator("a[href*='/video/']").first.get_attribute("href").split("/video/")[1].split("/")[0]
                url = fmt.format(vid)
                break
            except Exception:
                pass
        if not url and a.schedule:  # título com "#"/aspas às vezes não casa na lista a tempo; conferir no Studio, nunca reenviar
            c.close()
            print("AGENDADO-SEM-URL (conferir no Studio, não reenviar)")
            return
        if not url:
            pg.screenshot(path=str(PROFILE.parent / "erro.png"))
            c.close()
            sys.exit("ERRO: não confirmei a publicação no Studio; print em erro.png (ao lado do yt.py)")
        pg.wait_for_timeout(2000)
        c.close()
        print(url)


if __name__ == "__main__":
    a = parser().parse_args()
    login() if a.action == "login" else upload(a)
