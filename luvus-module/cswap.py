#!/usr/bin/env python3
"""Módulo luvus alex.cswap: widget de barra con la cuenta activa de cswap (Linux y Windows).
Solo stdlib, Python 3.9+. Nunca se imprimen emails ni organizaciones: solo alias o «cuenta N»."""
import json, os, re, shutil, subprocess, sys, time, uuid
from datetime import datetime, timezone

INTERVALO = 60      # s entre lecturas de cswap
HUERFANO = 600      # s sin poder hablar con luvus tras los que el demonio se retira
MODID = "alex.cswap"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("LUVUS_MODULE_STATE_DIR") or os.path.join(os.path.expanduser("~"), ".luvus", "modules", "state", MODID)
IDFILE = os.path.join(STATE, "daemon.id")
WIN = os.name == "nt"
NOWIN = 0x08000000 if WIN else 0   # CREATE_NO_WINDOW: ninguna llamada hija abre consola
SUF = "-win" if WIN else ""        # ids de acción/panel de Windows (ver luvus-module.toml)
UTF8 = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}   # alias con acentos desde cswap


def utf8_stdio():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")


def ruta_luvus(env=None):
    """LUVUS_BIN_PATH sin el « (deleted)» que Linux añade si el binario se reemplazó en disco."""
    p = (os.environ if env is None else env).get("LUVUS_BIN_PATH", "luvus").removesuffix(" (deleted)")
    return p if os.path.exists(p) else "luvus"


def ruta_cswap():
    # Con «.exe»: Windows busca antes en la carpeta actual y .PY suele estar en PATHEXT, así que
    # «cswap» a secas encontraba este mismo cswap.py (WinError 193).
    exe = "cswap.exe" if WIN else "cswap"
    return shutil.which(exe) or os.path.join(os.path.expanduser("~"), ".local", "bin", exe)


def cswap(*args, timeout=60, stdin=subprocess.DEVNULL):
    # stdin=DEVNULL: con DETACHED_PROCESS no hay stdin heredable y Windows rechazaría el handle.
    return subprocess.run([ruta_cswap(), *args], capture_output=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=stdin, creationflags=NOWIN, env={**os.environ, **UTF8})


def snapshot():
    r = cswap("list", "--json")
    if r.returncode or not r.stdout.strip():
        raise RuntimeError("cswap list ha devuelto %s: %s" % (r.returncode, r.stderr.strip()[-600:]))
    return json.loads(r.stdout)


def vivo():
    """Número de la cuenta con la que está Claude Code de verdad (no el slot al que apunta cswap)."""
    return str((json.loads(cswap("status", "--json").stdout).get("active") or {}).get("number", ""))


def nombre(a):
    return a.get("alias") or "cuenta %s" % a.get("number")


def pct(w, ahora=None):
    """% de una ventana; si su resetsAt ya pasó, 0."""
    if not w or w.get("pct") is None:
        return None
    r = w.get("resetsAt")
    if r:
        try:
            if datetime.fromisoformat(r.replace("Z", "+00:00")) <= (ahora or datetime.now(timezone.utc)):
                return 0.0
        except ValueError:
            pass
    return float(w["pct"])


def tono(p):
    if p is None:
        return "muted"
    return "error" if p >= 90 else "warning" if p >= 70 else "success"


def caducadas(snap):
    return [a for a in snap.get("accounts", []) if a.get("usageStatus") == "relogin_required"]


def viva(snap, n):
    a = next((a for a in snap.get("accounts", []) if str(a["number"]) == str(n)), None)
    return bool(a) and a.get("usageStatus") in (None, "ok")


def segmentos(snap, ahora=None):
    accs = snap.get("accounts", [])
    act = next((a for a in accs if a.get("active")), None)
    segs = []
    if act:
        u = act.get("usage") or {}
        segs.append({"type": "text", "text": nombre(act), "tone": "accent", "action": "switch" + SUF, "value": "rotar"})
        for et, k in (("5h", "fiveHour"), ("7d", "sevenDay")):
            p = pct(u.get(k), ahora)
            segs.append({"type": "text", "text": "%s %s" % (et, "?" if p is None else "%d%%" % round(p)), "tone": tono(p)})
    for a in caducadas(snap):
        if segs:
            segs.append({"type": "separator"})
        segs.append({"type": "badge", "text": "⚠ %s: login" % nombre(a), "tone": "error",
                     "action": "relogin" + SUF, "value": str(a["number"])})
    return segs


def compacto(segs):
    # Con poco sitio: solo la cuenta activa y los badges.
    return [s for s in segs if s["type"] == "badge" or s.get("action") == "switch" + SUF]


def push(segs):
    """True si luvus ha aceptado el widget."""
    cmd = [ruta_luvus(), "bar", "push", "--id", "cswap", "--region", "top-right", "--priority", "70",
           "--content", json.dumps(segs, ensure_ascii=False),
           "--compact-content", json.dumps(compacto(segs), ensure_ascii=False)]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=15, stdin=subprocess.DEVNULL,
                              creationflags=NOWIN).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False  # el demonio no debe morir por un fallo suelto


def once():
    try:
        segs = segmentos(snapshot())
        anotar("")
    except Exception as e:
        segs = [{"type": "text", "text": "cswap ?", "tone": "muted"}]
        anotar("%s: %s" % (type(e).__name__, e))
    return push(segs)


def anotar(error):
    """Motivo del último «cswap ?» en el estado del módulo y en `luvus module log`; nunca correos."""
    error = re.sub(r"[^\s@\"'<>]+@[^\s@\"'<>]+", "<correo>", error)
    if error:
        print(error, file=sys.stderr)
    try:
        with open(os.path.join(STATE, "error.txt"), "w", encoding="utf-8") as f:
            f.write(error)
    except OSError:
        pass


def token_actual():
    try:
        return open(IDFILE).read().strip()
    except OSError:
        return None


def daemon(token):
    """Se retira si otro `start` toma el relevo (el fichero ya no tiene su token) o si luvus no
    responde en HUERFANO segundos. Nadie lo mata por pid, así que un pid reutilizado no importa."""
    ok = proximo = time.monotonic()
    while token_actual() == token:
        ahora = time.monotonic()
        if ahora >= proximo:
            if once():
                ok = ahora
            proximo = ahora + INTERVALO
        if ahora - ok > HUERFANO:
            return
        time.sleep(2)


def lanzar_kwargs(win):
    """Argumentos de Popen para un demonio sin consola ni ventana, que sobreviva a quien lo lanza."""
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if win:  # DETACHED_PROCESS | CREATE_NO_WINDOW
        kw["creationflags"] = 0x00000008 | 0x08000000
    else:
        kw["start_new_session"] = True
    return kw


def start():
    """Arranque: toma el relevo del demonio anterior (su LUVUS_BIN_PATH puede ser viejo) y lanza uno nuevo."""
    os.makedirs(STATE, exist_ok=True)
    token = uuid.uuid4().hex
    with open(IDFILE, "w") as f:
        f.write(token)
    cmd = [sys.executable, os.path.join(HERE, "cswap.py"), "daemon", token]
    kw = lanzar_kwargs(WIN)
    if WIN:
        try:  # py.exe mete a su hijo en un Job que mata a los suyos al cerrar: salirse de él si se deja
            return subprocess.Popen(cmd, **{**kw, "creationflags": kw["creationflags"] | 0x01000000})
        except OSError:
            pass
    subprocess.Popen(cmd, **kw)


# --- Guía de re-login ---------------------------------------------------------------------------

def pausa(msg):
    try:
        input(msg)
    except EOFError:
        pass


def guardar(n):
    """Guarda el token con `cswap add` salvo que ya esté guardado (cswap-tray, en Windows, se
    adelanta). True si la cuenta vuelve a estar viva."""
    if viva(snapshot(), n):
        print("\nEl token ya estaba guardado (lo ha guardado cswap-tray u otro): doy la cuenta por buena.")
        return True
    print("\n> cswap add")
    if cswap("add", stdin=None).returncode != 0:
        print("(cswap add ha devuelto error)")
    return viva(snapshot(), n)


def guia():
    print("\n=== Re-login de una cuenta de Claude caducada ===")
    exp = caducadas(snapshot())
    if not exp:
        print("Ninguna cuenta pide login ahora mismo.")
        return pausa("Enter para cerrar.")
    n, nom = str(exp[0]["number"]), nombre(exp[0])
    print("Cuenta caducada: %s (n.º %s). Los comandos los lanzo yo; tú solo haces el /login." % (nom, n))
    print("\nAVISO: las credenciales de Claude Code son compartidas por TODOS los claude abiertos en este equipo.")
    print("       Cambiar de cuenta afecta a todos los que están corriendo, incluida la sesión que te trajo aquí.")
    try:
        pausa("Enter para continuar (Ctrl+C para dejarlo)... ")
    except KeyboardInterrupt:
        return
    print("\nMiro con qué cuenta está Claude Code ahora mismo...")
    ahora = vivo()
    ok = False
    if ahora == n:
        print("Ya habías iniciado sesión con esta cuenta: me salto el /login y solo guardo el token.")
        ok = guardar(n)
        if not ok:
            print("Con eso no ha bastado, vamos por el camino largo.")
    if not ok:
        if ahora == n:
            print("[1/3] Claude Code ya está en esta cuenta, no toco nada (cambiar ahora pisaría el login).")
        else:
            print("[1/3] Activo la cuenta %s para que el login caiga en su sitio\n> cswap switch %s" % (n, n))
            if cswap("switch", n, stdin=None).returncode != 0:
                print("(cswap switch ha devuelto error)")
        print("\n[2/3] Abro Claude Code. Dentro escribe /login e inicia sesión con la cuenta correcta.")
        print("      Cuando termine, sal con /exit para volver aquí.")
        pausa("Enter para continuar... ")
        claude = shutil.which("claude")
        if claude:
            subprocess.run([claude])
        else:
            print("No encuentro 'claude' en el PATH. Haz /login a mano y vuelve.")
            pausa("Enter cuando esté... ")
        print("\n[3/3] Guardo el token nuevo")
        ok = guardar(n)
    print()
    print("Listo: %s vuelve a estar operativa." % nom if ok else
          "%s sigue marcada como caducada. Repite el /login asegurándote de entrar con la cuenta correcta." % nom)
    once()
    pausa("Enter para cerrar.")


# --- Pruebas (sin red, sin cswap ni luvus reales) -----------------------------------------------

def selftest():
    import contextlib, io, tempfile
    global STATE, IDFILE, SUF, INTERVALO, HUERFANO
    ahora = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    futuro, pasado = "2026-12-19T00:00:00+00:00", "2026-12-18T01:30:00+00:00"
    snap = {"accounts": [
        {"number": 1, "alias": "uno", "active": True, "usageStatus": "ok",
         "usage": {"fiveHour": {"pct": 100, "resetsAt": pasado}, "sevenDay": {"pct": 75, "resetsAt": futuro}}},
        {"number": 2, "alias": None, "active": False, "usageStatus": "relogin_required", "usage": None,
         "email": "x@example.com"}]}
    assert [tono(x) for x in (None, 0, 69.9, 70, 89.9, 90, 100)] == \
        ["muted", "success", "success", "warning", "warning", "error", "error"]
    assert pct(snap["accounts"][0]["usage"]["fiveHour"], ahora) == 0.0   # ventana reiniciada
    assert pct(snap["accounts"][0]["usage"]["sevenDay"], ahora) == 75.0
    s = segmentos(snap, ahora)
    assert (s[1]["text"], s[1]["tone"]) == ("5h 0%", "success"), s
    assert (s[2]["text"], s[2]["tone"]) == ("7d 75%", "warning"), s
    b = s[-1]
    assert b["type"] == "badge" and b["tone"] == "error" and b["text"] == "⚠ cuenta 2: login" and b["action"] == "relogin" + SUF
    assert "example.com" not in json.dumps(s)
    # Ids de Windows: los del manifiesto llevan «-win»; el compacto conserva cuenta activa y badges.
    SUF = "-win"
    w = segmentos(snap, ahora)
    assert (w[0]["action"], w[-1]["action"]) == ("switch-win", "relogin-win"), w
    assert [x["type"] for x in compacto(w)] == ["text", "badge"], compacto(w)
    SUF = ""
    snap["accounts"][1]["usageStatus"] = "ok"
    assert all(x["type"] != "badge" for x in segmentos(snap, ahora))
    # Alias con acentos y emojis sobreviven al JSON que se pasa a luvus.
    assert json.loads(json.dumps([nombre({"alias": "Ñandú ✓"})], ensure_ascii=False)) == ["Ñandú ✓"]
    # Ruta de luvus: sin « (deleted)»; si no existe, «luvus» a secas.
    assert ruta_luvus({"LUVUS_BIN_PATH": sys.executable + " (deleted)"}) == sys.executable
    assert ruta_luvus({"LUVUS_BIN_PATH": "/no/existe/luvus (deleted)"}) == "luvus"
    assert ruta_luvus({}) == "luvus"
    # Lanzamiento: Windows = DETACHED_PROCESS|CREATE_NO_WINDOW; Linux = sesión nueva.
    assert lanzar_kwargs(True)["creationflags"] == 0x08000008 and "start_new_session" not in lanzar_kwargs(True)
    assert lanzar_kwargs(False) == {"stdin": -3, "stdout": -3, "stderr": -3, "start_new_session": True}
    # start() en «Windows» (Popen simulado): primero sale del Job; si no lo dejan, reintenta sin salir.
    with tempfile.TemporaryDirectory() as d:
        STATE, IDFILE = d, os.path.join(d, "daemon.id")
        llamadas, popen, win = [], subprocess.Popen, WIN
        def popen_f(cmd, **kw):
            llamadas.append(kw["creationflags"])
            if len(llamadas) == 1:
                raise PermissionError
        subprocess.Popen, globals()["WIN"] = popen_f, True
        try:
            start()
        finally:
            subprocess.Popen, globals()["WIN"] = popen, win
        assert llamadas == [0x09000008, 0x08000008] and token_actual(), llamadas
    # Demonio: se retira cuando otro start le quita el token y cuando luvus no responde; no antes.
    with tempfile.TemporaryDirectory() as d:
        STATE, IDFILE = d, os.path.join(d, "daemon.id")
        open(IDFILE, "w").write("viejo")
        globals()["once"], real_once = (lambda: False), once
        globals()["push"], real_push = (lambda segs: False), push
        t0 = time.monotonic()
        HUERFANO = 0.05
        daemon("viejo")
        assert 0 < time.monotonic() - t0 < 10     # huérfano: sale solo
        HUERFANO = 600
        open(IDFILE, "w").write("nuevo")
        t0 = time.monotonic()
        daemon("viejo")
        assert time.monotonic() - t0 < 1          # relevo: sale en el acto
        globals()["once"], globals()["push"] = real_once, real_push
    # El motivo de un «cswap ?» queda escrito, sin correos.
    with tempfile.TemporaryDirectory() as d:
        STATE = d
        with contextlib.redirect_stderr(io.StringIO()):
            anotar("RuntimeError: falla x@example.com (código 1)")
        assert open(os.path.join(d, "error.txt"), encoding="utf-8").read() == "RuntimeError: falla <correo> (código 1)"
    # Guía con un cswap de mentira: cada escenario devuelve las llamadas hechas y lo impreso.
    def guia_falsa(live, add_arregla, tray_antes=False):
        est, llamadas = {"viva": False, "live": live, "n": 0}, []
        def snapshot_f():
            est["n"] += 1
            if tray_antes and est["n"] > 1:
                est["viva"] = True
            return {"accounts": [{"number": 2, "alias": "dos", "active": False,
                                  "usageStatus": "ok" if est["viva"] else "relogin_required"}]}
        def cswap_f(*a, **k):
            llamadas.append(" ".join(a))
            if a[0] == "add" and add_arregla:
                est["viva"] = True
            if a[0] == "switch":
                est["live"] = a[1]
            return subprocess.CompletedProcess(a, 0, "", "")
        orig = {k: globals()[k] for k in ("snapshot", "cswap", "vivo", "pausa", "once")}
        globals().update(snapshot=snapshot_f, cswap=cswap_f, vivo=lambda: est["live"], pausa=lambda m: None, once=lambda: True)
        shutil_which, shutil.which = shutil.which, lambda c: None   # sin claude: el camino largo no lo abre
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                guia()
        finally:
            globals().update(orig)
            shutil.which = shutil_which
        return llamadas, out.getvalue()
    ll, txt = guia_falsa("2", True)
    assert ll == ["add"] and "vuelve a estar operativa" in txt and "TODOS los claude" in txt, (ll, txt)
    ll, txt = guia_falsa("1", True)
    assert ll == ["switch 2", "add"] and "vuelve a estar operativa" in txt, (ll, txt)
    ll, txt = guia_falsa("2", False)
    assert ll == ["add", "add"] and "sigue marcada como caducada" in txt, (ll, txt)
    ll, txt = guia_falsa("2", False, tray_antes=True)
    assert ll == [] and "ya estaba guardado" in txt and "vuelve a estar operativa" in txt, (ll, txt)
    assert "example.com" not in txt
    print("selftest ok (%s)" % ("windows" if WIN else "posix"))


if __name__ == "__main__":
    utf8_stdio()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "--selftest":
        selftest()
    elif cmd == "start":
        start()
    elif cmd == "daemon":
        daemon(sys.argv[2])
    elif cmd == "once":
        once()
    elif cmd == "switch":
        cswap("switch")
        once()
    elif cmd == "relogin":
        subprocess.run([ruta_luvus(), "module", "pane", "open", MODID, "relogin" + SUF, "--placement", "tab"],
                       capture_output=True, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    elif cmd == "guide":
        guia()
    else:
        sys.exit("uso: cswap.py --selftest|start|once|switch|relogin|guide")
