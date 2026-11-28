#!/usr/bin/env python3
"""Troca o título de um vídeo já enviado (agendado ou não) pelo Studio, no mesmo perfil do sau-yt.
uso: editar_titulo.py <video_id> "<novo título>" [--show]   (um só clique em Salvar; nunca reenvia o vídeo)"""
import sys, pathlib
from patchright.sync_api import sync_playwright
vid, titulo = sys.argv[1], sys.argv[2]
show = "--show" in sys.argv
PROFILE = pathlib.Path(__file__).parent / ".profile"
with sync_playwright() as p:
    c = p.chromium.launch_persistent_context(str(PROFILE), channel="chrome", headless=False, viewport={"width": 1280, "height": 900},
        args=[] if show else ["--window-position=-3000,-3000"])
    pg = c.pages[0] if c.pages else c.new_page(); pg.set_default_timeout(60_000)
    pg.goto(f"https://studio.youtube.com/video/{vid}/edit")
    if "accounts.google.com" in pg.url: sys.exit("ERRO: sessão expirada, rode: sau-yt login")
    box = pg.locator("#title-textarea #textbox"); box.wait_for()
    antes = box.inner_text()
    box.click(); pg.keyboard.press("Meta+A"); pg.keyboard.type(titulo[:100])
    print("digitado:", box.inner_text())
    pg.screenshot(path=str(PROFILE.parent / "yt_edit.png"))
    btn = pg.locator("#save"); print("save disabled?", btn.get_attribute("disabled"), "visivel", btn.is_visible())
    btn.click()
    pg.wait_for_timeout(10000)
    pg.screenshot(path=str(PROFILE.parent / "yt_after.png"))
    pg.goto(f"https://studio.youtube.com/video/{vid}/edit"); box = pg.locator("#title-textarea #textbox"); box.wait_for()
    print("antes:", antes); print("depois:", box.inner_text())
    c.close()
