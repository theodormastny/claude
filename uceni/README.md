# Učení – místo X / YouTube / Instagramu

Jednoduchá PWA (webová aplikace na plochu iPhonu) pro učení s ChatGPT (funguje i s ChatGPT Go, žádné API).

- **Rozpracovaná témata** s checklistem a procentem hotovo.
- **Nové téma** → otevře ChatGPT s připraveným promptem (ChatGPT navrhne checklist).
- **Pokračovat** → zkopíruje aktuální checklist do schránky a otevře ChatGPT (nebo uloženou konverzaci).
- **Checkpoint** → v ChatGPT napíšeš „checkpoint“, zkopíruješ blok a v aplikaci klepneš *Vložit checkpoint*.
- **Návrhy + kostka** 🎲 → 3 náhodné návrhy ze zásobníku `suggestions.json` + vlastní nápady.

## Instalace na iPhone
1. Otevři v Safari adresu aplikace (GitHub Pages: `…/uceni/`).
2. Sdílet → **Přidat na plochu**.
3. V aplikaci → Nastavení → **Zkopírovat instrukce** a vlož je do ChatGPT (Personalizace → Vlastní instrukce).
4. Volitelně: Zkratky → Automatizace → Aplikace (X, YouTube…) „Je otevřena“ → Otevřít URL aplikace.

## Formát checkpointu
```
CHECKPOINT
téma: Jak funguje auto
[x] Čtyřdobý cyklus
[ ] Převodovka a spojka
poznámka: příště převodovka
```

## Jak otevírat ChatGPT (Nastavení)
- **Odkaz ?q=** – `https://chatgpt.com/?q=…` (předvyplní prompt).
- **Zkratka** – `shortcuts://run-shortcut?name=Učení&input=text&text=…` → zkratka s akcí ChatGPT.
- **Jen kopírovat** – prompt jde jen do schránky.

Data jsou v `localStorage` telefonu – v Nastavení je export/import zálohy.

## Další krok
Agent, který denně přepíše `suggestions.json` aktuálními tématy z vybraných zdrojů (RSS apod.).
