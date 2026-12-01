"""
Extra posts for VIP relay channels (channels.json "vip": true), on top of the relayed signals. Brazil time, Mon–Fri.

  every pass   result of each relayed signal as soon as it closes: TP1 (stop to entry), TP2, stop, or exit at zero
  08:30        plano do dia: gold 4H by Arut's method (wick levels, zones, channel, log-Fibonacci, time cycle,
               two scenarios with an invalidation level) + today's high-impact economic calendar
  18:00        resultado do dia: every signal closed today, what it made, total in % of the account
  Fri 19:30    resultado da semana (after the forex close)
  Tue, Thu 12:00  short lesson (risk, lot size, how to follow a signal)

Results are counted in % of the account (Arut 2026-12-01: percent only, never dollars), the way the signals are meant
to be followed: 1% of the account risked per signal,
half closed at TP1 with the stop moved to the entry, the other half at TP2 or at zero. A limit entry that never fills
counts as nothing. Every number comes from market candles (Yahoo), the same check as the result cards: no AI, no
guesses. Called by daily.relay() on every relay pass (every 2 minutes while the watch run is on).
"""
import math
import os
import time
from datetime import datetime, timedelta

import scrape as S

TZ = S.TZ
ACCOUNT, RISK = 100.0, 0.01                          # account as 100% and risk per signal: every result is in % of the account
CHECK_EVERY = 8 * 60                                 # an open signal is re-checked against the market at most this often
KEEP_DAYS = 60                                       # closed results kept for the weekly and later summaries
WINDOW_MIN = 90                                      # a scheduled post can still be caught up this long after its time

# the VIP channel's own card style (scrape.CLEAN, the relayed signal cards): navy, green/red candles, gold price tag
BG, PANEL, GRID = S.CLEAN["bg"], "#16203A", S.CLEAN["grid"]
TEXT, MUTED = S.CLEAN["text"], S.CLEAN["muted"]
GOLD, GREEN, RED = S.CLEAN["gold"], S.CLEAN["buy"], S.CLEAN["sell"]
ORANGE, GREYC = GOLD, "#5A6680"
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


# ------------------------------------------------------------------ markets
def market(name):
    """(ticker, pip, decimals) for an instrument, FX pairs included (they are added on the fly by the parser)."""
    for n, t, pip, dec in S.TA_MARKETS + S.EXTRA_MARKETS:
        if n == name:
            return t, pip, dec
    if len(name) == 6 and name.isalpha():
        jpy = "JPY" in name
        S.EXTRA_MARKETS.append((name, f"{name}=X", 0.01 if jpy else 0.0001, 3 if jpy else 5))
        S.NAMES[name] = f"{name[:3]}/{name[3:]}"
        return market(name)
    return None


def br(x, dec):
    """Brazilian number: 3.643,60"""
    return f"{x:,.{dec}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")


def fmt(x, dec):
    return br(x, dec)


def money(x):
    s = br(abs(x), 2)
    return ("+" if x > 0 else "−" if x < 0 else "") + "$" + s


def pct(x):
    return (f"{x:+.2f}%" if x else "0,00%").replace(".", ",").replace("-", "−")


# ------------------------------------------------------------------ results of the relayed signals
def r_multiple(sig, status):
    """Result in R (1R = the risk of the signal) with half closed at TP1, the stop moved to the entry, half at TP2."""
    risk = abs(sig["entry"] - sig["sl"]) or 1e-12
    r1, r2 = abs(sig["tp1"] - sig["entry"]) / risk, abs(sig["tp2"] - sig["entry"]) / risk
    return {"SL": -1.0, "BE": 0.5 * r1, "TP1": 0.5 * r1, "TP2": 0.5 * r1 + 0.5 * r2}.get(status, 0.0)


def pips(sig, status):
    m = market(sig["name"])
    pip = m[1] if m else 1.0
    if sig["name"] == "XAUUSD":
        pip = 0.1
    risk = abs(sig["entry"] - sig["sl"]) / pip
    d1, d2 = abs(sig["tp1"] - sig["entry"]) / pip, abs(sig["tp2"] - sig["entry"]) / pip
    return {"SL": -risk, "BE": 0.5 * d1, "TP1": 0.5 * d1, "TP2": 0.5 * d1 + 0.5 * d2}.get(status, 0.0)


def track(rc, cd, live, outcome, result_card, send_photo, send_text, hour):
    """Check every open relayed signal; post its result once when it reaches TP1, TP2, the stop or zero."""
    now = time.time()
    ledger = cd.setdefault("ledger", [])
    since = cd.setdefault("vip_since", now)              # signals relayed before these posts started get no result post
    for sig in cd.get("signals", []):
        if sig["ts"] < since:
            continue
        st_ = sig.get("vip_st", "open")
        if st_ in ("TP2", "SL", "BE", "expired") or now - sig.get("vip_checked", 0) < CHECK_EVERY:
            continue
        if now - sig["ts"] > 6 * 86400:                  # Yahoo keeps 1-minute candles ~5 days: stop following
            continue
        if not market(sig["name"]):
            continue
        sig["vip_checked"] = now
        try:
            new, _ = outcome(sig, sig.get("basis", 0.0))
        except Exception as e:
            print(f"  ! vip: result check failed for {sig['name']}: {e}"); continue
        if new == st_ or new == "open" or (st_ == "TP1" and new == "TP1"):
            continue
        if new == "expired":
            sig["vip_st"] = "expired"
            continue
        if st_ == "TP1" and new == "SL":                  # after TP1 the stop sits at the entry: a stop now is the zero exit
            new = "BE"
        ok = False
        if new == "TP1":
            j = send_text(rc, tp1_text(sig, rc, cd), live)
            ok = bool(j.get("ok"))
        else:
            try:
                p, _ = result_card(rc, sig, new, sig.get("basis", 0.0))     # the channel's result card, our caption
                j = send_photo(rc, p, final_text(sig, new, rc, cd), live, hour)
            except Exception as e:
                print(f"  ! vip: result card failed for {sig['name']} ({e}): text instead")
                j = send_text(rc, final_text(sig, new, rc, cd), live)
            ok = bool(j.get("ok") or j.get("duplicate"))
        if ok and live:
            sig["vip_st"] = new
            rec = next((x for x in ledger if x["key"] == sig["key"] and abs(x["ts"] - sig["ts"]) < 60), None)
            row = dict(key=sig["key"], name=sig["name"], side=sig["side"], entry=sig["entry"], ts=sig["ts"], status=new,
                       r=r_multiple(sig, new), pips=pips(sig, new), closed=now if new != "TP1" else None, tp1_at=now)
            if rec:
                row["tp1_at"] = rec.get("tp1_at", now)
                rec.update(row)
            else:
                ledger.append(row)
    cd["ledger"] = [x for x in ledger if now - x["ts"] < KEEP_DAYS * 86400]


# ------------------------------------------------------------------ copy (Portuguese, conversion-first)
# Rules (Arut 2026-12-01, from Copywriting Secrets, $100M Leads, Sell Like Crazy, Expert Secrets): the first line is a hook
# that stops the scroll (a number, a result, curiosity) and every hook stands on a real number from the candles; then
# problem → agitate → solution; proof in % of the account (never dollars, Arut 2026-12-01);
# losses shown openly (trust sells); every post ends with ONE call to action that turns a reader into a trader.
NOTE = "⚠️ Não é recomendação de investimento."


def pick(cd, key, options):
    """Rotate hook variants so the channel never repeats the same opening twice in a row."""
    i = (cd.setdefault("vip_rot", {}).get(key, -1) + 1) % len(options)
    cd["vip_rot"][key] = i
    return options[i]


def usd(r):
    """Result of r risk units in % of the account (the name stays for the callers; no dollars anywhere)."""
    return pct(r * RISK * 100)


def ladder(r):
    return f"📊 Resultado na conta: {usd(r)} · risco de 1% por sinal"


def cta(rc, cd, kind):
    own = rc.get("cta")                                  # channels.json "cta": a fixed call to action (e.g. a manager handle)
    if own:
        return f"👉 {own}"
    opts = {"win": ["👉 Quem copiou, ganhou. Quem só leu, assistiu. No próximo sinal abra a ordem na hora: ativo → Nova ordem → Stop e TP.",
                    "👉 O próximo sinal chega aqui. Notificações do canal LIGADAS 🔔 e FxPro aberta: entre em 1 minuto.",
                    "👉 Ainda sem operar? Deposite hoje e esteja pronto para o próximo sinal. Ele não espera."],
            "loss": ["👉 O próximo sinal chega aqui. Mesmo plano, mesma disciplina: 1% de risco e stop sempre.",
                     "👉 Quem respeita o stop está vivo para o próximo TP. Notificações LIGADAS 🔔"],
            "plan": ["👉 O sinal chega aqui na hora. Deixe a FxPro aberta e as notificações LIGADAS 🔔: você só copia.",
                     "👉 Conta pronta antes da abertura de Londres = você pega o primeiro movimento do dia."],
            "summary": ["👉 Amanhã às 08:30 sai o plano do dia. Esteja com a conta pronta: quem chega atrasado só vê o resultado.",
                        "👉 Quer esse resultado na SUA conta? Deposite, ligue as notificações 🔔 e copie o próximo sinal."]}[kind]
    return pick(cd, "cta_" + kind, opts)


def held(sig):
    h = (time.time() - sig["ts"]) / 3600
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} dias"


def record(cd):
    """Open track record (Cialdini: authority and social proof from evidence, not claims): every closed signal since day one."""
    rows = [x for x in cd.get("ledger", []) if x.get("closed")]
    if not rows:
        return ""
    w = sum(1 for x in rows if x["r"] > 0)
    tot = sum(x["r"] for x in rows)
    since = datetime.fromtimestamp(cd.get("vip_since", rows[0]["ts"]), TZ)
    return (f"📒 Histórico aberto desde {since:%d/%m}: {len(rows)} operaç{'ão' if len(rows) == 1 else 'ões'}, {w} no lucro ({w / len(rows) * 100:.0f}%), "
            f"total {usd(tot)} na conta. Todas aqui no canal, inclusive os stops.")


def money_line(sig, status):
    r = r_multiple(sig, status)
    return f"💰 Na conta, risco de 1%: {usd(r)}"


def tp1_text(sig, rc=None, cd=None):
    rc, cd = rc or {}, cd if cd is not None else {}
    name, side = S.pname(sig["name"]), S.side_word(sig["side"])
    dec = market(sig["name"])[2] if sig["name"] != "XAUUSD" else 1
    r = r_multiple(sig, "TP1")
    hook = pick(cd, "tp1", [f"💸 {name} já pagou {usd(r)} e o resto roda SEM RISCO",
                            f"✅ TP1 batido em {name} {side} em {held(sig)}: quem entrou já está no lucro",
                            f"⏱ {held(sig)} de operação e {name} já bateu o TP1"])
    return "\n".join([hook, "",
                      f"TP1 {fmt(sig['tp1'], dec)} atingido. Metade fechada no lucro e stop movido para a entrada.",
                      f"Agora o pior cenário é sair no zero. O melhor: TP2 em {fmt(sig['tp2'], dec)}.", "",
                      ladder(r), "", cta(rc, cd, "win"), "", NOTE])


def final_text(sig, status, rc=None, cd=None):
    rc, cd = rc or {}, cd if cd is not None else {}
    name, side = S.pname(sig["name"]), S.side_word(sig["side"])
    r = r_multiple(sig, status)
    if status == "TP2":
        hook = pick(cd, "tp2", [f"🎯 ALVO FINAL! {name} {side} pagou {usd(r)} na conta",
                                f"🔥 {name}: TP1 + TP2 batidos. Operação completa no verde ({held(sig)})",
                                f"💰 {usd(r)} na conta com UM sinal: {name} foi até o alvo final"])
        body = ["Isso não é sorte, é gestão: 1% de risco, metade no TP1, stop na entrada, metade no TP2."]
        kind = "win"
    elif status == "BE":
        hook = pick(cd, "be", [f"⚖️ {name}: TP1 no bolso e saída no zero. Lucro garantido de {usd(r)}",
                               f"🛡 O preço voltou em {name}, mas quem seguiu o plano saiu com {usd(r)}"])
        body = ["O stop já estava na entrada: o mercado virou e a conta não perdeu nada. É assim que o VIP protege o seu dinheiro."]
        kind = "win"
    else:
        hook = pick(cd, "sl", [f"❌ Stop em {name} {side}: −1% da conta. Nem um centavo a mais",
                               f"❌ {name} bateu o stop. Perda pequena e controlada: −1% da conta"])
        body = [f"O preço foi contra a entrada em {held(sig)}. Sem desculpa e sem apagar post: stop é stop.",
                "Stop faz parte do jogo, e é por isso que arriscamos só 1%: o stop custa 1%, nunca a conta.",
                "Quem respeita o stop está na próxima operação. Quem afasta o stop, fica sem conta."]
        kind = "loss"
    rec = record(cd)
    return "\n".join([hook, ""] + body + ["", ladder(r)] + ([rec] if rec else []) + ["", cta(rc, cd, kind), "", NOTE])


# ------------------------------------------------------------------ scheduled posts
def due(cd, key, at, now):
    """Is the post `key` scheduled at `at` (hh, mm, BRT) due now and not done today?"""
    start = now.replace(hour=at[0], minute=at[1], second=0, microsecond=0)
    done = cd.setdefault("vip_done", {})
    k = f"{now:%Y-%m-%d}:{key}"
    return k if start <= now < start + timedelta(minutes=WINDOW_MIN) and k not in done else None


def run(rc, cd, live, outcome, result_card, send_photo, send_album, send_text, basis):
    now = datetime.now(TZ)
    hour = now.hour
    try:
        track(rc, cd, live, outcome, result_card, send_photo, send_text, hour)
    except Exception as e:
        print(f"  ! vip: results failed: {e}")
        S.FAILURES.append(f"vip results {rc['chat']}")
    if now.weekday() >= 5:
        return
    jobs = [("plan", (8, 30), lambda: post_plan(rc, cd, live, send_photo, send_text, basis)),
            ("day", (18, 0), lambda: post_summary(rc, cd, live, send_photo, send_text, "day")),
            ("lesson", (12, 0), lambda: post_lesson(rc, cd, live, send_text)) if now.weekday() in (1, 3) else None,
            ("week", (19, 30), lambda: post_summary(rc, cd, live, send_photo, send_text, "week")) if now.weekday() == 4 else None]
    for job in filter(None, jobs):
        k = due(cd, job[0], job[1], now)
        if not k:
            continue
        try:
            ok = job[2]()
        except Exception as e:
            print(f"  ! vip: {job[0]} failed: {e}")
            S.FAILURES.append(f"vip {job[0]} {rc['chat']}")
            ok = False
        if ok and live:
            cd["vip_done"][k] = time.time()
        cd["vip_done"] = {a: b for a, b in cd["vip_done"].items() if time.time() - b < 3 * 86400}


# ------------------------------------------------------------------ results of the day / week
def closed_between(cd, t0, t1):
    rows = [x for x in cd.get("ledger", []) if x.get("closed") and t0 <= x["closed"] < t1]
    return sorted(rows, key=lambda x: x["closed"])


def post_summary(rc, cd, live, send_photo, send_text, period):
    now = datetime.now(TZ)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    t0 = (day0 - timedelta(days=now.weekday())) if period == "week" else day0
    last = cd.get("vip_day_t", 0)                        # the day summary picks up what closed after yesterday's one
    start = last if period == "day" and 0 < time.time() - last < 4 * 86400 else t0.timestamp()
    rows = closed_between(cd, start, time.time())
    running = [s for s in cd.get("signals", []) if s.get("vip_st", "open") in ("open", "TP1")
               and time.time() - s["ts"] < 86400 * 2 and market(s["name"])]
    for x in rows + running:
        market(x["name"])                                # FX pairs get their display name
    title = "Resultado do dia" if period == "day" else "Resultado da semana"
    when = (f"{DIAS[now.weekday()].capitalize()}, {now.day} de {MESES[now.month]}" if period == "day" else
            f"{t0:%d/%m} a {now:%d/%m}")
    if not rows:
        if period == "day" and not running:
            print("  · vip: no closed signal today and none running: no day summary"); return True
        txt = [pick(cd, "none", ["⏳ Hoje o mercado não deu entrada limpa. E isso também é dinheiro: conta parada não perde.",
                                 "🧘 Dia sem operação fechada. Disciplina é esperar o sinal certo, não inventar entrada."])
               if period == "day" else f"📊 {title} · {when}: nenhuma operação fechada.", ""]
        if running:
            txt += ["Ainda em andamento:"] + [f"• {S.pname(s['name'])} {S.side_word(s['side'])}"
                                              + (" (TP1 já no bolso, stop na entrada)" if s.get('vip_st') == 'TP1' else "")
                                              for s in running] + [""]
        txt += [cta(rc, cd, "summary")]
        ok = bool(send_text(rc, "\n".join(txt), live).get("ok"))
        if ok and live and period == "day":
            cd["vip_day_t"] = time.time()
        return ok
    total_r = sum(x["r"] for x in rows)
    wins = sum(1 for x in rows if x["status"] in ("TP2", "BE"))
    losses = sum(1 for x in rows if x["status"] == "SL")
    p = summary_card(rows, title, when, period, t0)
    n = len(rows)
    if period == "day":
        hook = (pick(cd, "day_win", [f"💰 Hoje o VIP pagou {usd(total_r)} na conta",
                                     f"📈 {wins} de {n} no lucro hoje: {usd(total_r)} na conta",
                                     f"🔥 Dia verde no VIP: nós seguimos TODOS os sinais e fechamos {usd(total_r)}"]) if total_r > 0 else
                pick(cd, "day_loss", [f"📉 Dia vermelho: {usd(total_r)}. Os números completos, sem esconder nada",
                                      f"❌ Hoje o mercado cobrou: {usd(total_r)} da conta. Veja por que isso não assusta"]))
    else:
        hook = (pick(cd, "week_win", [f"🏆 Semana fechada: {usd(total_r)} na conta seguindo TODOS os sinais",
                                      f"💰 {usd(total_r)} na conta em uma semana de VIP",
                                      f"📊 {n} operações, {wins} no lucro: a semana pagou {usd(total_r)}"]) if total_r > 0 else
                pick(cd, "week_loss", [f"📉 Semana no vermelho: {usd(total_r)}. Sem filtro, como sempre",
                                       f"❌ Semana difícil: {usd(total_r)} da conta. Os números e o que vem agora"]))
    cap = [hook, ""]
    for x in rows:
        icon = {"TP2": "🎯", "BE": "⚖️", "SL": "❌"}[x["status"]]
        lab = {"TP2": "TP1 + TP2", "BE": "TP1 + zero", "SL": "stop"}[x["status"]]
        cap.append(f"{icon} {S.pname(x['name'])} {S.side_word(x['side'])}: {lab}, {usd(x['r'])}")
    cap += ["", f"No lucro: {wins} · no stop: {losses}", ladder(total_r)]
    if total_r <= 0:
        cap += ["Com 1% de risco, um dia ruim custa pouco. Quem para agora perde a recuperação."]
    if running:
        cap += ["", "⏳ Em andamento: " + ", ".join(f"{S.pname(s['name'])} {S.side_word(s['side'])}" for s in running)]
    rec = record(cd)
    cap += ([rec] if rec and period == "week" else []) + ["", cta(rc, cd, "summary"), "",
            "Como nós contamos: entramos em TODOS os sinais, 1% de risco, metade no TP1 com stop na entrada, metade no TP2.",
            "⚠️ Resultado passado não garante resultado futuro."]
    ok = bool(send_photo(rc, p, "\n".join(cap), live, now.hour).get("ok"))
    if ok and live and period == "day":
        cd["vip_day_t"] = time.time()
    return ok


def summary_card(rows, title, when, period, t0):
    plt = S._mpl()
    fig = plt.figure(figsize=(8, 8), dpi=150, facecolor=BG)
    fig.text(0.06, 0.94, title.upper(), fontsize=24, fontweight="bold", color=TEXT, va="top")
    fig.text(0.06, 0.885, when, fontsize=13, color=MUTED, va="top")
    total_r = sum(x["r"] for x in rows)
    tot = total_r * RISK * 100
    fig.text(0.94, 0.94, pct(tot), fontsize=26, fontweight="bold", color=GREEN if tot >= 0 else RED, va="top", ha="right")
    fig.text(0.94, 0.885, "da conta", fontsize=13, color=MUTED, va="top", ha="right")
    ax = fig.add_axes([0.06, 0.40, 0.88, 0.43], facecolor=PANEL)
    ax.grid(False)
    ax.set_xlim(0, 1)
    n = len(rows)
    show = rows[-12:]
    ax.set_ylim(len(show) + 0.6, -0.4)
    ax.axis("off")
    for i, x in enumerate(show):
        col = GREEN if x["r"] > 0 else RED if x["r"] < 0 else MUTED
        lab = {"TP2": "TP1 + TP2", "BE": "TP1 + ZERO", "SL": "STOP"}[x["status"]]
        when_ = datetime.fromtimestamp(x["closed"], TZ)
        ax.text(0.02, i + 0.1, (f"{when_:%H:%M}" if period == "day" else f"{DIAS[when_.weekday()][:3]} {when_:%H:%M}"),
                color=MUTED, fontsize=12, va="center")
        ax.text(0.22, i + 0.1, f"{S.pname(x['name'])} {S.side_word(x['side'])}", color=TEXT, fontsize=13, fontweight="bold", va="center")
        ax.text(0.60, i + 0.1, lab, color=col, fontsize=12, fontweight="bold", va="center")
        ax.text(0.98, i + 0.1, usd(x["r"]), color=col, fontsize=13, fontweight="bold", va="center", ha="right")
        if i < len(show) - 1:
            ax.axhline(i + 0.6, color=GRID, lw=0.8)
    if n > len(show):
        ax.text(0.02, len(show) + 0.3, f"+ {n - len(show)} operações anteriores no total", color=MUTED, fontsize=11)
    # equity line: account after each closed trade
    ax2 = fig.add_axes([0.13, 0.13, 0.81, 0.22], facecolor=BG)
    ax2.grid(False)
    eq, v = [0.0], 0.0                                   # account change in %, trade after trade
    for x in rows:
        v += x["r"] * RISK * 100
        eq.append(v)
    ax2.plot(range(len(eq)), eq, color=GREEN if eq[-1] >= 0 else RED, lw=2.4)
    ax2.fill_between(range(len(eq)), 0, eq, color=GREEN if eq[-1] >= 0 else RED, alpha=0.15)
    ax2.axhline(0, color=GREYC, lw=0.8, ls=(0, (3, 3)))
    for s_ in ax2.spines.values():
        s_.set_visible(False)
    ax2.tick_params(colors=MUTED, labelsize=9)
    ax2.set_xticks([])
    ax2.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: pct(y)))
    ax2.text(0, 1.04, "Conta em %, operação a operação", transform=ax2.transAxes, color=MUTED, fontsize=10)
    wins = sum(1 for x in rows if x["r"] > 0)
    fig.text(0.06, 0.06, f"{len(rows)} operações · {wins} no lucro · {len(rows) - wins} no stop · risco 1% por sinal, metade no TP1 "
                         "com stop na entrada", fontsize=9.5, color=MUTED)
    fig.text(0.06, 0.03, "Resultados passados não garantem resultados futuros · não é recomendação de investimento", fontsize=9, color=MUTED)
    return save(fig, f"vip_{period}.png")


def save(fig, name):
    if S.BRAND:                                          # channel signature (channels.json "brand"), as on the signal cards
        fig.text(0.94, 0.015, S.BRAND, fontsize=12, color=GOLD, fontweight="bold", ha="right", va="bottom")
    os.makedirs(S.CHART_DIR, exist_ok=True)
    p = os.path.join(S.CHART_DIR, name)
    fig.savefig(p, dpi=150, facecolor=BG)
    S._mpl().close(fig)
    return p


# ------------------------------------------------------------------ morning plan: gold by Arut's method
FIB_T = (8, 13, 21, 34, 55)
FIB_R = (0.236, 0.382, 0.5, 0.618, 0.786)


def fractals(df, k=5):
    hi, lo = [], []
    H, L = df["High"].values, df["Low"].values
    for i in range(k, len(df) - k):
        if H[i] == max(H[i - k:i + k + 1]):
            hi.append(i)
        if L[i] == min(L[i - k:i + k + 1]):
            lo.append(i)
    return hi, lo


def method(df):
    """Arut's method on 4H candles, from wick tips only."""
    import numpy as np
    H, L, C = df["High"].values, df["Low"].values, df["Close"].values
    n, px = len(df), float(C[-1])
    e20 = df["Close"].ewm(span=20).mean().values
    e50 = df["Close"].ewm(span=50).mean().values
    trend = "up" if px > max(e20[-1], e50[-1]) else "down" if px < min(e20[-1], e50[-1]) else "flat"
    hi, lo = fractals(df)
    lv = sorted({round(float(H[i]), 2) for i in hi} | {round(float(L[i]), 2) for i in lo})
    above = [v for v in lv if v > px * 1.001]
    below = [v for v in lv if v < px * 0.999][::-1]
    look = slice(max(0, n - 120), n)
    i_hi = int(np.argmax(H[look])) + look.start
    i_lo = int(np.argmin(L[look])) + look.start
    top, bot = float(H[i_hi]), float(L[i_lo])
    up_leg = i_lo < i_hi                                 # last leg up (low then high) or down (high then low)
    lt, lb = math.log(top), math.log(bot)
    if up_leg:                                           # after an impulse up: grid 1 on the low, 0 on the high
        fib = {f: math.exp(lt - f * (lt - lb)) for f in FIB_R}
    else:                                                # after a fall: retracements up from the low
        fib = {f: math.exp(lb + f * (lt - lb)) for f in FIB_R}
    ext = {e: math.exp(lb + e * (lt - lb)) if not up_leg else math.exp(lt - e * (lt - lb)) for e in (1.236, 1.414, 1.618)}
    # channel: slope of the last 120 candles, upper line through the highest wick, lower through the lowest, mid dashed
    x = np.arange(look.start, n)
    b, a = np.polyfit(x, C[look], 1)
    up_off = max(H[look] - (a + b * x))
    lo_off = min(L[look] - (a + b * x))
    chan = dict(a=a, b=b, up=up_off, lo=lo_off, x0=look.start)
    ch_up, ch_lo = a + b * (n - 1) + up_off, a + b * (n - 1) + lo_off
    # time cycle: candles since the last extreme (inclusive) and the next Fibonacci count
    last_ext = max(i_hi, i_lo)
    bars = n - last_ext
    nxt = next((f for f in FIB_T if f > bars), FIB_T[-1] + 34)
    turn_at = df.index[-1] + timedelta(hours=4 * (nxt - bars))
    r1 = above[0] if above else top
    s1 = below[0] if below else bot
    r2 = next((v for v in above if v >= r1 * 1.004), max(top, r1 * 1.008))
    s2 = next((v for v in below if v <= s1 * 0.996), min(bot, s1 * 0.992))
    tr_ = (df["High"] - df["Low"]).values[-14:].mean()   # average 4H range: zone depth
    zw = max(0.5 * tr_, px * 0.0006)
    return dict(px=px, e20=float(e20[-1]), e50=float(e50[-1]), trend=trend, top=top, bot=bot, i_hi=i_hi, i_lo=i_lo,
                up_leg=up_leg, fib=fib, ext=ext, chan=chan, ch_up=float(ch_up), ch_lo=float(ch_lo), bars=bars, nxt=nxt,
                turn_at=turn_at, last_ext="topo" if i_hi > i_lo else "fundo", res=(r1, r1 + zw), sup=(s1 - zw, s1),
                r2=r2, s2=s2, levels=sorted(set(above[:3] + below[:3])))


def plan_chart(df, m, basis_note):
    import numpy as np
    import matplotlib.patches as mp
    plt = S._mpl()
    view = df.iloc[-110:]
    off = len(df) - len(view)
    fig = plt.figure(figsize=(8, 8), dpi=150, facecolor=BG)
    fig.text(0.05, 0.955, "OURO", fontsize=30, fontweight="bold", color=TEXT, va="top")
    now = datetime.now(TZ)
    fig.text(0.05, 0.89, f"Gráfico 4H  ·  Plano do dia  ·  {now:%d}/{now:%m}", fontsize=12.5, color=MUTED, va="top")
    fig.text(0.95, 0.955, fmt(m["px"], 2), fontsize=26, fontweight="bold", color=GOLD, va="top", ha="right")
    tr = {"up": ("Tendência de alta (acima das EMA 20 e 50)", GREEN), "down": ("Tendência de baixa (abaixo das EMA 20 e 50)", RED),
          "flat": ("Lateral (entre as EMA 20 e 50)", GOLD)}[m["trend"]]
    fig.text(0.95, 0.89, tr[0], fontsize=11, color=tr[1], va="top", ha="right")
    ax = fig.add_axes([0.05, 0.36, 0.90, 0.48], facecolor=BG)
    ax.grid(False)
    n = len(view)
    lo_ = min(view["Low"].min(), m["s2"], m["sup"][0])
    hi_ = max(view["High"].max(), m["r2"], m["res"][1])
    pad = (hi_ - lo_) * 0.06
    ax.set_ylim(lo_ - pad, hi_ + pad)
    ax.set_xlim(-1, n + 16)
    # zones
    for (a, b), col, lab in ((m["res"], RED, "zona de venda / resistência"), (m["sup"], GREEN, "zona de compra / suporte")):
        ax.add_patch(mp.Rectangle((0, a), n + 16, b - a, color=col, alpha=0.14, lw=0))
        ax.text(1, b if col == RED else a, " " + lab, color=col, fontsize=8.5, va="bottom" if col == RED else "top", fontweight="bold")
    # target zones (gold) between neighbouring Fibonacci levels in the scenario direction
    for a, b in ((m["r2"], m["r2"] * 1.0015), (m["s2"] * 0.9985, m["s2"])):
        ax.add_patch(mp.Rectangle((n - 6, a), 22, b - a, color=GOLD, alpha=0.25, lw=0))
    # log-Fibonacci grid
    for f, v in m["fib"].items():
        if lo_ - pad < v < hi_ + pad:
            ax.axhline(v, color=GOLD, lw=0.6, ls=(0, (1, 3)), alpha=0.7)
            ax.text(n + 15.5, v, f"{f:g}".replace(".", ","), color=GOLD, fontsize=7.5, va="center", ha="right")
    # channel
    xs = np.arange(n)
    base = m["chan"]["a"] + m["chan"]["b"] * (xs + off)
    for o, ls in ((m["chan"]["up"], "-"), (m["chan"]["lo"], "-"), ((m["chan"]["up"] + m["chan"]["lo"]) / 2, (0, (4, 4)))):
        ax.plot(xs, base + o, color=MUTED, lw=1.0, ls=ls, alpha=0.8)
    # wick levels
    for v in m["levels"]:
        if lo_ - pad < v < hi_ + pad:
            ax.axhline(v, color=GREYC, lw=0.7, ls=(0, (6, 4)))
    # EMA
    ax.plot(xs, df["Close"].ewm(span=20).mean().values[off:], color="#E6E6EB", lw=1.1)
    ax.plot(xs, df["Close"].ewm(span=50).mean().values[off:], color="#5AAAE6", lw=1.1)
    # candles: orange up, grey down
    for i, (o, h, l, c) in enumerate(zip(view["Open"], view["High"], view["Low"], view["Close"])):
        col = GREEN if c >= o else RED
        ax.plot([i, i], [l, h], color=col, lw=0.8)
        ax.add_patch(mp.Rectangle((i - 0.32, min(o, c)), 0.64, max(abs(c - o), (hi_ - lo_) * 0.0008), color=col, lw=0))
    # time cycle
    t_bar = n - 1 + (m["nxt"] - m["bars"])
    if t_bar < n + 16:
        ax.axvline(t_bar, color=ORANGE, lw=1, ls=(0, (2, 3)))
        ax.text(t_bar, hi_ + pad * 0.6, f" ciclo {m['nxt']}", color=ORANGE, fontsize=8, va="top")
    # price tag
    ax.axhline(m["px"], color=ORANGE, lw=0.8)
    ax.text(n + 15.5, m["px"], f" {fmt(m['px'], 2)}", color=BG, fontsize=8.5, va="center", ha="right", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.25", fc=ORANGE, ec="none"))
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.yaxis.tick_right()
    ax.set_yticks([])
    ax.set_xticks([])
    for s_ in ax.spines.values():
        s_.set_visible(False)
    ax.text(0.01, 0.985, "sombras · canal · Fibonacci log · EMA 20/50", transform=ax.transAxes, color=MUTED, fontsize=8, va="top")
    # scenarios
    bull = ("Alta", GREEN, f"Fechar 4H acima de {fmt(m['res'][1], 2)}", f"Alvo {fmt(m['r2'], 2)}", f"Cancela abaixo de {fmt(m['sup'][0], 2)}")
    bear = ("Baixa", RED, f"Fechar 4H abaixo de {fmt(m['sup'][0], 2)}", f"Alvo {fmt(m['s2'], 2)}", f"Cancela acima de {fmt(m['res'][1], 2)}")
    sc = [bear, bull] if m["trend"] == "down" else [bull, bear]
    for k, ((t, col, a, b, c), lab) in enumerate(zip(sc, ("Cenário principal", "Alternativo"))):
        x0 = 0.05 + k * 0.46
        fig.patches.append(mp.FancyBboxPatch((x0, 0.13), 0.44, 0.19, boxstyle="round,pad=0.008", transform=fig.transFigure,
                                             fc=PANEL, ec="none"))
        fig.text(x0 + 0.02, 0.30, f"{lab}: {t}", color=col, fontsize=12.5, fontweight="bold", va="top")
        fig.text(x0 + 0.02, 0.255, a, color=TEXT, fontsize=11, va="top")
        fig.text(x0 + 0.02, 0.215, b, color=GOLD, fontsize=11, va="top", fontweight="bold")
        fig.text(x0 + 0.02, 0.175, c, color=MUTED, fontsize=11, va="top")
    fig.text(0.05, 0.085, f"Ciclo de tempo: {m['bars']} candles 4H desde o último {m['last_ext']}; próximo número de Fibonacci {m['nxt']} "
                          f"(≈ {m['turn_at']:%d/%m %H:%M} BRT).", fontsize=9.5, color=MUTED)
    fig.text(0.05, 0.05, f"Preço spot (futuro GC=F menos {basis_note}). Análise, não é recomendação de investimento.", fontsize=9, color=MUTED)
    return save(fig, "vip_plan.png")


def calendar_today():
    """Today's high-impact events (BRT) from the ForexFactory weekly feed. Empty list when it cannot be read."""
    try:
        import requests
        j = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", headers=S.UA, timeout=20).json()
    except Exception as e:
        print(f"  · vip: calendar not read ({e})"); return []
    today = datetime.now(TZ).date()
    out = []
    for e in j:
        try:
            t = datetime.fromisoformat(e["date"]).astimezone(TZ)
        except Exception:
            continue
        if t.date() == today and e.get("impact") == "High" and e.get("country") in ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "CNY"):
            out.append((t, e["country"], e["title"]))
    return sorted(out)[:6]


def post_plan(rc, cd, live, send_photo, send_text, basis):
    tk = market("XAUUSD")[0]
    df = S.load_tf(tk, "4h") - basis
    df = df[df["High"] > 0]
    m = method(df)
    p = plan_chart(df, m, f"${basis:.0f}")
    main_up = m["trend"] != "down"
    now = datetime.now(TZ)
    ev = calendar_today()
    up = f"fechar 4H acima de {fmt(m['res'][1], 2)} → alvo {fmt(m['r2'], 2)} · cancela abaixo de {fmt(m['sup'][0], 2)}"
    dn = f"fechar 4H abaixo de {fmt(m['sup'][0], 2)} → alvo {fmt(m['s2'], 2)} · cancela acima de {fmt(m['res'][1], 2)}"
    room = min(m["res"][0] - m["px"], m["px"] - m["sup"][1])
    usd_ev = [e for e in ev if e[1] == "USD"]
    if usd_ev:                                           # dollar news moves gold; other currencies' news does not count here
        t, c, title = usd_ev[0]
        hook = f"🚨 Hoje às {t:%H:%M} sai {title} nos EUA: é a hora em que o ouro costuma disparar"
    else:
        hook = pick(cd, "plan", [f"⚡ Ouro a ${max(room, 0):.0f} de uma zona-chave: o dia decide em {fmt(m['res'][0], 0)} ou {fmt(m['sup'][1], 0)}",
                                 f"🎯 Os 2 níveis do ouro que decidem o seu dia: {fmt(m['res'][0], 0)} e {fmt(m['sup'][1], 0)}",
                                 "☀️ O mapa do ouro para hoje: onde comprar, onde vender e onde o plano morre"])
    cap = [hook, "",
           f"🥇 Ouro {fmt(m['px'], 2)} · " + {"up": "tendência de alta no 4H", "down": "tendência de baixa no 4H",
                                              "flat": "lateral no 4H"}[m["trend"]],
           f"🔴 Zona de venda: {fmt(m['res'][0], 2)}–{fmt(m['res'][1], 2)}",
           f"🟢 Zona de compra: {fmt(m['sup'][0], 2)}–{fmt(m['sup'][1], 2)}", "",
           f"📈 Principal: {up if main_up else dn}", f"📉 Alternativo: {dn if main_up else up}", ""]
    if ev:
        cap.append("🗓 Notícias fortes hoje (BRT):")
        cap += [f"• {t:%H:%M} {c} · {title}" for t, c, title in ev]
        cap += ["Nada de entrada nova 15 min antes: o spread abre e o preço pula o stop.", ""]
    cap += [cta(rc, cd, "plan"), "", "⚠️ Análise, não é recomendação de investimento."]
    return bool(send_photo(rc, p, "\n".join(cap), live, now.hour).get("ok"))


# ------------------------------------------------------------------ lessons (Tue, Thu)
LESSONS = [   # hook → problem → agitate → solution → one call to action (Copywriting Secrets PAS + $100M Leads hook/retain/reward)
    "💀 Por que a maioria das contas quebra no primeiro mês (e como a sua não vai)\n\nO problema não é o sinal. É o tamanho da "
    "entrada. Quem arrisca 10% por operação quebra com 10 stops, e 10 stops seguidos acontecem com QUALQUER método.\n\nRegra do VIP: "
    "1% por operação. Nem 10 stops seguidos tiram você do jogo: a conta segue com ~90%.\n\n👉 Antes do próximo sinal, anote: quanto é 1% da sua conta?",
    "🧮 O cálculo de 30 segundos que separa trader de apostador\n\nLote = risco em $ ÷ (pips até o stop × valor do pip).\nEUR/USD: risco "
    "1% de uma conta de $1.000 = $10, stop de 20 pips, 0,01 lote vale $0,10 por pip → 10 ÷ (20 × 0,10) = 0,05 lote.\nOuro: 0,01 lote = $1 a cada $1 de movimento.\n\n"
    "👉 Faça a conta do próximo sinal ANTES de entrar. Quem calcula, fica. Quem chuta, sai.",
    "🛡 O truque que transforma metade das operações em lucro garantido\n\nBateu o TP1? Feche metade e leve o stop para a entrada. A "
    "partir daí o mercado pode fazer o que quiser: o pior cenário é sair no zero com o lucro da primeira metade no bolso.\n\n👉 No próximo "
    "TP1, faça isso em 10 segundos: Modificar posição → Stop = preço de entrada.",
    "⏰ AGORA ou LIMITE? O erro que faz você entrar no preço errado\n\n«AGORA» = entre no preço atual. «LIMITE» = ordem pendente no "
    "preço de entrada. Correr atrás do preço depois que ele já andou destrói a relação risco/retorno.\n\nSe a ordem limitada não executar "
    "em 24 horas, cancele: a operação não existiu.\n\n👉 Próximo sinal LIMITE: coloque a ordem pendente e esqueça a tela.",
    "📱 Como abrir um sinal na FxPro em 60 segundos\n\n1. Abra o ativo e toque em Nova ordem.\n2. Compra ou Venda (ou ordem pendente, "
    "se for LIMITE).\n3. Volume para 1% de risco.\n4. Stop Loss e Take Profit ANTES de confirmar.\n\nNunca entre sem stop. Nunca.\n\n"
    "👉 Deixe a FxPro logada agora. Quando o sinal chegar, são 60 segundos.",
    "🕐 O horário em que o dinheiro de verdade entra no mercado\n\nEntre 5h e 13h (BRT) Londres e Nova York estão abertas: spread "
    "baixo, movimento limpo. Fora disso, e 15 minutos antes de notícia forte, o spread abre e o preço pula o seu stop.\n\n"
    "👉 Programe o seu dia: notificações do canal LIGADAS 🔔 das 5h às 13h.",
    "📉 5 stops seguidos. E o método continua lucrando. Como?\n\nUm método com 60% de acerto tem, em 100 operações, sequências de 5 "
    "ou 6 stops. É matemática, não azar. Com 1% de risco, 6 stops custam 6% da conta, e a conta continua viva para a sequência de alvos seguinte.\n\n"
    "👉 A única forma de perder a recuperação é parar no meio. O próximo sinal chega aqui.",
    "🚫 O hábito que transforma −1% em −30%\n\n«Vou afastar o stop só um pouquinho…» Assim nasce a conta zerada. O stop é o ponto "
    "onde a ideia da operação morre. Afastar o stop não salva a operação: só aumenta o tamanho do enterro.\n\n"
    "👉 Bateu o stop? Aceite, respire e espere o próximo sinal. O VIP não para.",
    "🎰 Alavancagem 1:1000 não deixa você rico. Isso deixa\n\nAlavancagem só decide quanto de margem a corretora bloqueia. O seu "
    "risco real é lote × distância até o stop. Quem calcula pela alavancagem máxima aposta. Quem calcula pelo stop, opera.\n\n"
    "👉 Regra de ouro: calcule SEMPRE pelo stop. 1% de risco, nada mais.",
    "💸 A taxa invisível que come o seu lucro na quarta-feira\n\nOperação aberta depois das 18h (BRT) paga ou recebe swap. Na quarta "
    "o swap é TRIPLO. Em operação curta pesa pouco; no ouro segurado por dias, come parte do lucro.\n\n"
    "👉 Sinais do VIP são feitos para fechar rápido: siga TP1 e TP2 e o swap quase não existe.",
    "📓 O caderno que fez traders medianos virarem consistentes\n\nAnote cada entrada: ativo, lote, resultado e se seguiu o plano. "
    "Em 30 dias você descobre onde perde dinheiro, e quase sempre é em entrada fora do sinal ou stop afastado.\n\n"
    "👉 Comece hoje: a primeira linha do diário é o próximo sinal do VIP.",
    "🤑 Quanto dá para ganhar por mês? A resposta honesta\n\nNão existe número fixo, e mês "
    "negativo existe. Quem promete 100% ao mês está vendendo risco. O que multiplica dinheiro é tempo + juros compostos + conta maior.\n\n"
    "👉 Toda sexta o resultado da semana sai aqui em % da conta, com os stops. Julgue pelos números, não por promessas.",
]


def post_lesson(rc, cd, live, send_text):
    i = cd.get("vip_lesson", 0) % len(LESSONS)
    j = send_text(rc, LESSONS[i], live)
    if j.get("ok") and live:
        cd["vip_lesson"] = i + 1
    return bool(j.get("ok"))
