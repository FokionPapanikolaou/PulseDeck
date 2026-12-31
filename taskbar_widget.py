import tkinter as tk
import psutil
import ctypes
import sys
import os
import winreg
import json
import subprocess
import threading
import queue
import time
import webbrowser
import urllib.request
import urllib.parse
import http.client
import traceback
import re
from ctypes import wintypes
import faulthandler
import socket
import random
import secrets
import unicodedata

APP_NAME = 'PulseDeck'       # internal identity: config dir, mutex, registry, Store package
DISPLAY_NAME = 'PulseDeck'   # user-visible product name (rebrand)
VERSION  = '2.16.0'
_START_MONO = time.monotonic()   # process start, for "just restarted?" checks

# ── Diagnostics log ────────────────────────────────────────────────────
# Always on, but quiet: a healthy session writes nothing at all. What does
# get written is a background thread dying, an uncaught error, a Tk callback
# error, or the first occurrence of each distinct swallowed exception (see
# _note). The file lives next to config.json and is capped at 256 KB with
# one rotated copy, so it can never grow without bound. NETCPURAM_DEBUG=1
# additionally enables verbose tracing and faulthandler for native crashes.
_DEBUG = os.environ.get('NETCPURAM_DEBUG') == '1'
_LOG_MAX = 256 * 1024
_log_seen = set()
_log_buf = []                # lines logged before CONFIG_DIR exists
_log_lock = threading.Lock()
_log_header_done = False

def _debug_log_path():
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, 'frozen', False) else __file__))
    return os.path.join(base, 'widget_debug.log')

def _log_path():
    d = globals().get('CONFIG_DIR')
    return os.path.join(d, 'pulsedeck.log') if d else None

def _log(msg):
    """Append a timestamped line to the diagnostics log. Never raises."""
    try:
        line = time.strftime('%Y-%m-%d %H:%M:%S ') + str(msg).rstrip() + '\n'
        with _log_lock:
            p = _log_path()
            if p is None:
                if len(_log_buf) < 200:
                    _log_buf.append(line)
                return
            try:
                if os.path.getsize(p) > _LOG_MAX:
                    os.replace(p, p + '.1')
            except OSError:
                pass
            global _log_header_done
            with open(p, 'a', encoding='utf-8') as f:
                if not _log_header_done:
                    # context for a bug report: which build on which Windows
                    _log_header_done = True
                    try:
                        wb = sys.getwindowsversion().build
                    except Exception:
                        wb = '?'
                    kind = ('store' if globals().get('_is_msix') and _is_msix()
                            else 'frozen' if getattr(sys, 'frozen', False) else 'script')
                    f.write(time.strftime('%Y-%m-%d %H:%M:%S ')
                            + f'=== {globals().get("DISPLAY_NAME", "PulseDeck")} '
                            f'{globals().get("VERSION", "?")} ({kind}) on Windows '
                            f'build {wb}, Python {sys.version.split()[0]} ===\n')
                if _log_buf:
                    f.writelines(_log_buf)
                    _log_buf.clear()
                f.write(line)
    except Exception:
        pass

def _trace(msg):
    """Verbose tracing - only with NETCPURAM_DEBUG=1."""
    if _DEBUG:
        _log(msg)

def _note(where, exc, tb=False):
    """Record a swallowed exception once per distinct bug per session.

    `where` names the function; the key also includes the frame the error was
    raised in, so two different bugs in one function are both recorded while
    the same bug firing on every refresh is written only once. Processes that
    vanish or refuse access are routine and never logged.
    """
    try:
        if isinstance(exc, (psutil.NoSuchProcess, psutil.AccessDenied)):
            return
        t = exc.__traceback__
        last = None
        while t is not None:
            last, t = t, t.tb_next
        at = f'{last.tb_frame.f_code.co_name}:{last.tb_lineno}' if last else '?'
        key = (where, type(exc).__name__, at)
        if key in _log_seen or len(_log_seen) >= 500:
            return
        _log_seen.add(key)
        msg = f'{where}: {type(exc).__name__}: {exc}  (at {at})'
        if tb:
            msg += '\n' + ''.join(traceback.format_exception(exc)).rstrip()
        _log(msg)
    except Exception:
        pass

def _excepthook(exc, val, tb):
    _log('UNCAUGHT:\n' + ''.join(traceback.format_exception(exc, val, tb)).rstrip())
sys.excepthook = _excepthook

def _thread_excepthook(a):
    # a background thread dying silently is the worst kind of bug: the value
    # it maintained just stops updating, with no error anywhere
    _log(f'THREAD {getattr(a.thread, "name", "?")} DIED:\n'
         + ''.join(traceback.format_exception(a.exc_type, a.exc_value,
                                              a.exc_traceback)).rstrip())
try:
    threading.excepthook = _thread_excepthook
except Exception as _swallowed:
    _note('<module>', _swallowed)

if _DEBUG:
    try:
        _logf = open(_debug_log_path(), 'a', buffering=1, encoding='utf-8')
        faulthandler.enable(_logf)
    except Exception as _swallowed:
        _note('<module>', _swallowed)

# ── Translations ───────────────────────────────────────────────────────
LANGS = ['en', 'el', 'es', 'de', 'fr', 'it', 'pt', 'ru']   # order shown in menu
LANG_NAMES = {'en': 'English', 'el': 'Ελληνικά', 'es': 'Español',
              'de': 'Deutsch', 'fr': 'Français', 'it': 'Italiano',
              'pt': 'Português', 'ru': 'Русский'}

T = {
 'en': {'metrics':'Metrics','position':'Position','size':'Size','opacity':'Opacity',
        'refresh':'Refresh rate','netunit':'Network unit','reposition':'Reset position',
        'fullscreen':'Hide in fullscreen','startup':'Start with Windows','language':'Language',
        'close':'Close','left':'Left','center':'Center','right':'Right',
        'small':'Small','normal':'Normal','large':'Large',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Network',
        'toast_on':'Will start with Windows ✓','toast_off':'Removed from startup.'},
 'el': {'metrics':'Ενδείξεις','position':'Θέση','size':'Μέγεθος','opacity':'Διαφάνεια',
        'refresh':'Ανανέωση','netunit':'Μονάδα δικτύου','reposition':'Επανατοποθέτηση',
        'fullscreen':'Κρύψιμο σε fullscreen','startup':'Εκκίνηση με Windows','language':'Γλώσσα',
        'close':'Κλείσιμο','left':'Αριστερά','center':'Κέντρο','right':'Δεξιά',
        'small':'Μικρό','normal':'Κανονικό','large':'Μεγάλο',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Δίκτυο',
        'toast_on':'Θα ξεκινάει με τα Windows ✓','toast_off':'Αφαιρέθηκε από την εκκίνηση.'},
 'es': {'metrics':'Indicadores','position':'Posición','size':'Tamaño','opacity':'Opacidad',
        'refresh':'Frecuencia','netunit':'Unidad de red','reposition':'Restablecer posición',
        'fullscreen':'Ocultar en pantalla completa','startup':'Iniciar con Windows','language':'Idioma',
        'close':'Cerrar','left':'Izquierda','center':'Centro','right':'Derecha',
        'small':'Pequeño','normal':'Normal','large':'Grande',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Red',
        'toast_on':'Se iniciará con Windows ✓','toast_off':'Eliminado del inicio.'},
 'de': {'metrics':'Anzeigen','position':'Position','size':'Größe','opacity':'Transparenz',
        'refresh':'Aktualisierung','netunit':'Netzwerkeinheit','reposition':'Position zurücksetzen',
        'fullscreen':'Im Vollbild ausblenden','startup':'Mit Windows starten','language':'Sprache',
        'close':'Schließen','left':'Links','center':'Mitte','right':'Rechts',
        'small':'Klein','normal':'Normal','large':'Groß',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Netzwerk',
        'toast_on':'Startet mit Windows ✓','toast_off':'Aus dem Autostart entfernt.'},
 'fr': {'metrics':'Indicateurs','position':'Position','size':'Taille','opacity':'Opacité',
        'refresh':'Rafraîchissement','netunit':'Unité réseau','reposition':'Réinitialiser la position',
        'fullscreen':'Masquer en plein écran','startup':'Démarrer avec Windows','language':'Langue',
        'close':'Fermer','left':'Gauche','center':'Centre','right':'Droite',
        'small':'Petit','normal':'Normal','large':'Grand',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Réseau',
        'toast_on':'Démarre avec Windows ✓','toast_off':'Retiré du démarrage.'},
 'it': {'metrics':'Indicatori','position':'Posizione','size':'Dimensione','opacity':'Opacità',
        'refresh':'Aggiornamento','netunit':'Unità di rete','reposition':'Reimposta posizione',
        'fullscreen':'Nascondi a schermo intero','startup':'Avvia con Windows','language':'Lingua',
        'close':'Chiudi','left':'Sinistra','center':'Centro','right':'Destra',
        'small':'Piccolo','normal':'Normale','large':'Grande',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Rete',
        'toast_on':'Si avvierà con Windows ✓','toast_off':'Rimosso dall\'avvio.'},
 'pt': {'metrics':'Indicadores','position':'Posição','size':'Tamanho','opacity':'Opacidade',
        'refresh':'Atualização','netunit':'Unidade de rede','reposition':'Repor posição',
        'fullscreen':'Ocultar em tela cheia','startup':'Iniciar com o Windows','language':'Idioma',
        'close':'Fechar','left':'Esquerda','center':'Centro','right':'Direita',
        'small':'Pequeno','normal':'Normal','large':'Grande',
        'net_bytes':'MB/s (bytes)','net_bits':'Mbps (bits)',
        'cpu':'CPU','ram':'RAM','net':'Rede',
        'toast_on':'Inicia com o Windows ✓','toast_off':'Removido da inicialização.'},
 'ru': {'metrics':'Показатели','position':'Позиция','size':'Размер','opacity':'Прозрачность',
        'refresh':'Обновление','netunit':'Единица сети','reposition':'Сбросить позицию',
        'fullscreen':'Скрывать в полноэкранном','startup':'Запуск с Windows','language':'Язык',
        'close':'Закрыть','left':'Слева','center':'По центру','right':'Справа',
        'small':'Маленький','normal':'Обычный','large':'Большой',
        'net_bytes':'МБ/с (байты)','net_bits':'Мбит/с (биты)',
        'cpu':'ЦП','ram':'ОЗУ','net':'Сеть',
        'toast_on':'Будет запускаться с Windows ✓','toast_off':'Удалено из автозапуска.'},
}

# Extra strings added later (disk/battery/theme/sparklines) merged into T below
EXTRA = {
 'en': {'disk':'Disk','batt':'Battery','theme':'Theme','sparklines':'Mini graphs','details':'Details','cpu_freq':'CPU speed (GHz)','ram_gb':'RAM in GB','gpu':'GPU','cpu_name':'CPU name','layout':'Layout','horizontal':'Horizontal','vertical':'Vertical','stacked':'Two rows (stacked)','weather':'Weather','setcity':'Set city…'},
 'el': {'disk':'Δίσκος','batt':'Μπαταρία','theme':'Θέμα','sparklines':'Mini γραφήματα','details':'Λεπτομέρειες','cpu_freq':'Ταχύτητα CPU (GHz)','ram_gb':'RAM σε GB','gpu':'GPU','cpu_name':'Όνομα CPU','layout':'Διάταξη','horizontal':'Οριζόντια','vertical':'Κάθετη','stacked':'Δύο σειρές','weather':'Καιρός','setcity':'Ορισμός πόλης…'},
 'es': {'disk':'Disco','batt':'Batería','theme':'Tema','sparklines':'Mini gráficos','details':'Detalles','cpu_freq':'Velocidad CPU (GHz)','ram_gb':'RAM en GB','gpu':'GPU','cpu_name':'Nombre CPU','layout':'Disposición','horizontal':'Horizontal','vertical':'Vertical','stacked':'Two rows (stacked)','weather':'Tiempo','setcity':'Ciudad…'},
 'de': {'disk':'Festplatte','batt':'Akku','theme':'Design','sparklines':'Mini-Diagramme','details':'Details','cpu_freq':'CPU-Takt (GHz)','ram_gb':'RAM in GB','gpu':'GPU','cpu_name':'CPU-Name','layout':'Layout','horizontal':'Horizontal','vertical':'Vertikal','stacked':'Zwei Zeilen','weather':'Wetter','setcity':'Stadt…'},
 'fr': {'disk':'Disque','batt':'Batterie','theme':'Thème','sparklines':'Mini-graphiques','details':'Détails','cpu_freq':'Vitesse CPU (GHz)','ram_gb':'RAM en Go','gpu':'GPU','cpu_name':'Nom du CPU','layout':'Disposition','horizontal':'Horizontale','vertical':'Verticale','stacked':'Deux lignes','weather':'Météo','setcity':'Ville…'},
 'it': {'disk':'Disco','batt':'Batteria','theme':'Tema','sparklines':'Mini grafici','details':'Dettagli','cpu_freq':'Velocità CPU (GHz)','ram_gb':'RAM in GB','gpu':'GPU','cpu_name':'Nome CPU','layout':'Disposizione','horizontal':'Orizzontale','vertical':'Verticale','stacked':'Due righe','weather':'Meteo','setcity':'Città…'},
 'pt': {'disk':'Disco','batt':'Bateria','theme':'Tema','sparklines':'Mini gráficos','details':'Detalhes','cpu_freq':'Velocidade CPU (GHz)','ram_gb':'RAM em GB','gpu':'GPU','cpu_name':'Nome CPU','layout':'Disposição','horizontal':'Horizontal','vertical':'Vertical','stacked':'Two rows (stacked)','weather':'Tempo','setcity':'Cidade…'},
 'ru': {'disk':'Диск','batt':'Батарея','theme':'Тема','sparklines':'Мини-графики','details':'Детали','cpu_freq':'Частота ЦП (ГГц)','ram_gb':'ОЗУ в ГБ','gpu':'GPU','cpu_name':'Имя ЦП','layout':'Раскладка','horizontal':'Горизонтально','vertical':'Вертикально','stacked':'Две строки','weather':'Погода','setcity':'Город…'},
}
for _lng, _d in EXTRA.items():
    T.setdefault(_lng, {}).update(_d)

# ── Donations (set these to your own links) ────────────────────────────
DONATE_PAYPAL  = 'https://www.paypal.com/donate/?hosted_button_id=PHZG592VLQAFA'
DONATE_REVOLUT = 'https://revolut.me/fokionpap'

DONATE_LABEL = {
 'en':'Donate','el':'Δωρεά','es':'Donar','de':'Spenden',
 'fr':'Faire un don','it':'Dona','pt':'Doar','ru':'Поддержать',
}
DONATE_MSG = {
 'en':'This widget is free.\nIf you enjoy it, consider a small donation 💜',
 'el':'Αυτό το widget είναι δωρεάν.\nΑν σου αρέσει, σκέψου μια μικρή δωρεά 💜',
 'es':'Este widget es gratis.\nSi te gusta, considera una pequeña donación 💜',
 'de':'Dieses Widget ist kostenlos.\nWenn es dir gefällt, freue ich mich über eine Spende 💜',
 'fr':'Ce widget est gratuit.\nSi vous l’aimez, pensez à un petit don 💜',
 'it':'Questo widget è gratuito.\nSe ti piace, considera una piccola donazione 💜',
 'pt':'Este widget é gratuito.\nSe gostares, considera uma pequena doação 💜',
 'ru':'Этот виджет бесплатный.\nЕсли он вам нравится, поддержите автора 💜',
}
TRANSP_LABEL = {
 'en':'Transparent background','el':'Διάφανο φόντο','es':'Fondo transparente',
 'de':'Transparenter Hintergrund','fr':'Fond transparent','it':'Sfondo trasparente',
 'pt':'Fundo transparente','ru':'Прозрачный фон',
}
BG_LABEL = {
 'en':'Background','el':'Φόντο','es':'Fondo','de':'Hintergrund',
 'fr':'Arrière-plan','it':'Sfondo','pt':'Fundo','ru':'Фон',
}
LOCK_LABEL = {
 'en':'Lock position','el':'Κλείδωμα θέσης','es':'Bloquear posición',
 'de':'Position sperren','fr':'Verrouiller la position','it':'Blocca posizione',
 'pt':'Bloquear posição','ru':'Заблокировать позицию',
}
ONTASKBAR_LABEL = {
 'en':'On the taskbar','el':'Πάνω στη μπάρα','es':'En la barra de tareas',
 'de':'Auf der Taskleiste','fr':'Sur la barre des tâches','it':'Sulla barra',
 'pt':'Na barra de tarefas','ru':'На панели задач',
}
DISKS_LABEL = {
 'en':'Disks (space)','el':'Δίσκοι (χώρος)','es':'Discos (espacio)',
 'de':'Laufwerke (Platz)','fr':'Disques (espace)','it':'Dischi (spazio)',
 'pt':'Discos (espaço)','ru':'Диски (место)',
}
TOOLTIPS_LABEL = {
 'en':'Hover details','el':'Λεπτομέρειες (hover)','es':'Detalles al pasar',
 'de':'Hover-Details','fr':'Détails au survol','it':'Dettagli al passaggio',
 'pt':'Detalhes ao passar','ru':'Подсказки при наведении',
}
# tooltip body strings, per language
TIP = {
 'en':{'top':'Top processes','used':'Used','free':'Free','total':'Total','session':'Session',
       'cores':'Cores','source':'Windows counters','charging':'Charging','onbatt':'On battery',
       'timeleft':'Time left','now':'Now','perdisk':'Per-disk · read / write','status':'Status',
       'sampling':'sampling…','loading':'loading…','vramused':'VRAM used','temp':'Temperature',
       'feels':'Feels like','humidity':'Humidity','wind':'Wind','forecast':'Forecast','signal':'Signal',
       'ping':'Ping'},
 'el':{'top':'Κορυφαίες διεργασίες','used':'Σε χρήση','free':'Ελεύθερα','total':'Σύνολο','session':'Συνεδρία',
       'cores':'Πυρήνες','source':'Μετρητές Windows','charging':'Φόρτιση','onbatt':'Στη μπαταρία',
       'timeleft':'Απομένει','now':'Τώρα','perdisk':'Ανά δίσκο · ανάγν./εγγρ.','status':'Κατάσταση',
       'sampling':'δειγματοληψία…','loading':'φόρτωση…','vramused':'VRAM σε χρήση','temp':'Θερμοκρασία',
       'feels':'Αίσθηση','humidity':'Υγρασία','wind':'Άνεμος','forecast':'Πρόγνωση','signal':'Σήμα',
       'ping':'Ping'},
 'es':{'top':'Procesos principales','used':'Usado','free':'Libre','total':'Total','session':'Sesión',
       'cores':'Núcleos','source':'Contadores de Windows','charging':'Cargando','onbatt':'Con batería',
       'timeleft':'Restante','now':'Ahora','perdisk':'Por disco · lect./escr.','status':'Estado',
       'sampling':'muestreando…','loading':'cargando…','vramused':'VRAM usada','temp':'Temperatura',
       'feels':'Sensación','humidity':'Humedad','wind':'Viento','forecast':'Pronóstico','signal':'Señal',
       'ping':'Ping'},
 'de':{'top':'Top-Prozesse','used':'Belegt','free':'Frei','total':'Gesamt','session':'Sitzung',
       'cores':'Kerne','source':'Windows-Zähler','charging':'Lädt','onbatt':'Akkubetrieb',
       'timeleft':'Restzeit','now':'Jetzt','perdisk':'Pro Datenträger · L/S','status':'Status',
       'sampling':'Abtastung…','loading':'lädt…','vramused':'VRAM belegt','temp':'Temperatur',
       'feels':'Gefühlt','humidity':'Luftfeuchte','wind':'Wind','forecast':'Vorhersage','signal':'Signal',
       'ping':'Ping'},
 'fr':{'top':'Processus principaux','used':'Utilisé','free':'Libre','total':'Total','session':'Session',
       'cores':'Cœurs','source':'Compteurs Windows','charging':'En charge','onbatt':'Sur batterie',
       'timeleft':'Restant','now':'Maintenant','perdisk':'Par disque · lect./écr.','status':'État',
       'sampling':'échantillonnage…','loading':'chargement…','vramused':'VRAM utilisée','temp':'Température',
       'feels':'Ressenti','humidity':'Humidité','wind':'Vent','forecast':'Prévisions','signal':'Signal',
       'ping':'Ping'},
 'it':{'top':'Processi principali','used':'Usato','free':'Libero','total':'Totale','session':'Sessione',
       'cores':'Core','source':'Contatori Windows','charging':'In carica','onbatt':'A batteria',
       'timeleft':'Rimanente','now':'Ora','perdisk':'Per disco · lett./scritt.','status':'Stato',
       'sampling':'campionamento…','loading':'caricamento…','vramused':'VRAM usata','temp':'Temperatura',
       'feels':'Percepita','humidity':'Umidità','wind':'Vento','forecast':'Previsioni','signal':'Segnale',
       'ping':'Ping'},
 'pt':{'top':'Processos principais','used':'Usado','free':'Livre','total':'Total','session':'Sessão',
       'cores':'Núcleos','source':'Contadores do Windows','charging':'Carregando','onbatt':'Na bateria',
       'timeleft':'Restante','now':'Agora','perdisk':'Por disco · leit./escr.','status':'Estado',
       'sampling':'amostragem…','loading':'carregando…','vramused':'VRAM usada','temp':'Temperatura',
       'feels':'Sensação','humidity':'Humidade','wind':'Vento','forecast':'Previsão','signal':'Sinal',
       'ping':'Ping'},
 'ru':{'top':'Топ процессы','used':'Занято','free':'Свободно','total':'Всего','session':'Сессия',
       'cores':'Ядра','source':'Счётчики Windows','charging':'Зарядка','onbatt':'От батареи',
       'timeleft':'Осталось','now':'Сейчас','perdisk':'По дискам · чт./зап.','status':'Состояние',
       'sampling':'выборка…','loading':'загрузка…','vramused':'VRAM занято','temp':'Температура',
       'feels':'Ощущается','humidity':'Влажность','wind':'Ветер','forecast':'Прогноз','signal':'Сигнал',
       'ping':'Пинг'},
}
# localized short weekday names (Mon=0 … Sun=6)
WDAYS = {
 'en':['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],
 'el':['Δευ','Τρι','Τετ','Πεμ','Παρ','Σαβ','Κυρ'],
 'es':['Lun','Mar','Mié','Jue','Vie','Sáb','Dom'],
 'de':['Mo','Di','Mi','Do','Fr','Sa','So'],
 'fr':['Lun','Mar','Mer','Jeu','Ven','Sam','Dim'],
 'it':['Lun','Mar','Mer','Gio','Ven','Sab','Dom'],
 'pt':['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'],
 'ru':['Пн','Вт','Ср','Чт','Пт','Сб','Вс'],
}
UPDATE_LABEL = {
 'en':'Update available','el':'Διαθέσιμη ενημέρωση','es':'Actualización disponible',
 'de':'Update verfügbar','fr':'Mise à jour disponible','it':'Aggiornamento disponibile',
 'pt':'Atualização disponível','ru':'Доступно обновление',
}
CHECKUPD_LABEL = {
 'en':'Check for updates','el':'Έλεγχος ενημερώσεων','es':'Buscar actualizaciones',
 'de':'Nach Updates suchen','fr':'Rechercher des mises à jour','it':'Cerca aggiornamenti',
 'pt':'Procurar atualizações','ru':'Проверять обновления',
}
PERF_ALERT_TITLE = {
 'en':{'cpu':'High CPU load','ram':'High RAM usage','batt':'Battery low'},
 'el':{'cpu':'Υψηλό φορτίο CPU','ram':'Υψηλή χρήση RAM','batt':'Χαμηλή μπαταρία'},
 'es':{'cpu':'Carga de CPU alta','ram':'Uso de RAM alto','batt':'Batería baja'},
 'de':{'cpu':'Hohe CPU-Last','ram':'Hohe RAM-Nutzung','batt':'Akku schwach'},
 'fr':{'cpu':'Charge CPU élevée','ram':'Utilisation RAM élevée','batt':'Batterie faible'},
 'it':{'cpu':'CPU molto carica','ram':'RAM molto usata','batt':'Batteria scarica'},
 'pt':{'cpu':'CPU sobrecarregada','ram':'Uso de RAM alto','batt':'Bateria fraca'},
 'ru':{'cpu':'Высокая загрузка CPU','ram':'Высокое использование RAM','batt':'Низкий заряд батареи'},
}
# ── power consumption (v2.7) ──
POWER_LABEL = {
 'en':'Power','el':'Ισχύς','es':'Potencia','de':'Leistung',
 'fr':'Puissance','it':'Potenza','pt':'Potência','ru':'Мощность',
}
# ── Customize Window labels (v2.6) ──
CUST_LABELS = {
 'en':{'title':'PulseDeck — Customize','general':'General','metrics':'Metrics',
       'appearance':'Appearance','alerts':'Alerts','system':'System','about':'About',
       'superuser':'Superuser',
       'su_sub':'Shortcuts into advanced, normally-hidden Windows panels.',
       'su_god':'God Mode','su_god_d':'Every Control Panel task in one searchable list',
       'su_dev':'Developer Mode','su_dev_d':'Open Settings → For developers (sideloading, terminal…)',
       'su_msconfig':'System Configuration','su_msconfig_d':'msconfig — boot options, services, startup',
       'su_regedit':'Registry Editor','su_regedit_d':'regedit — edit the Windows registry (careful!)',
       'su_gpedit':'Group Policy Editor','su_gpedit_d':'gpedit.msc — local policies (Pro editions)',
       'su_services':'Services','su_services_d':'services.msc — start/stop Windows services',
       'su_startup':'Startup folder','su_startup_d':'shell:startup — apps that launch at sign-in',
       'su_sys32':'System32 folder','su_sys32_d':'Open the Windows System32 directory',
       'reset':'Reset to defaults','apply':'Apply','close':'Close',
       'live_hint':'Click Apply to save',
       'show_hide':'Show & order','drag_hint':'Drag ☰ to reorder',
       'always_last':'Always last (recommended)',
       'manage_drives':'Drives to show','set_city':'Set city',
       'refresh_rate':'Refresh rate','language':'Language',
       'lock_pos':'Lock position','reset_pos':'Reset position',
       'startup':'Start with Windows','check_upd':'Check for updates',
       'theme':'Theme','size':'Size','background':'Background',
       'orientation':'Orientation','stacked':'Two rows (stacked)',
       'sparklines':'Mini graphs','on_taskbar':'Sit on taskbar',
       'tooltips':'Hover details','hide_fs':'Hide when an app goes fullscreen',
       'quakes_on':'Earthquake alerts','sources':'Sources','felt_level':'Felt level',
       'manual_loc':'Manual location','recent_evt':'Recent events',
       'donate':'Donate','github':'View on GitHub','store':'Microsoft Store',
       'website':'Website','version':'Version'},
 'el':{'title':'PulseDeck — Προσαρμογή','general':'Γενικά','metrics':'Ενδείξεις',
       'appearance':'Εμφάνιση','alerts':'Ειδοποιήσεις','system':'Σύστημα','about':'Σχετικά',
       'superuser':'Superuser',
       'su_sub':'Συντομεύσεις σε προχωρημένους, κρυμμένους πίνακες των Windows.',
       'su_god':'God Mode','su_god_d':'Όλες οι εργασίες του Πίνακα Ελέγχου σε μία λίστα',
       'su_dev':'Λειτουργία προγραμματιστή','su_dev_d':'Άνοιγμα Ρυθμίσεις → Για προγραμματιστές',
       'su_msconfig':'Ρύθμιση συστήματος','su_msconfig_d':'msconfig — εκκίνηση, υπηρεσίες, startup',
       'su_regedit':'Επεξεργαστής μητρώου','su_regedit_d':'regedit — επεξεργασία μητρώου (προσοχή!)',
       'su_gpedit':'Πολιτικές ομάδας','su_gpedit_d':'gpedit.msc — τοπικές πολιτικές (εκδόσεις Pro)',
       'su_services':'Υπηρεσίες','su_services_d':'services.msc — έναρξη/διακοπή υπηρεσιών',
       'su_startup':'Φάκελος εκκίνησης','su_startup_d':'shell:startup — εφαρμογές που ξεκινούν στην είσοδο',
       'su_sys32':'Φάκελος System32','su_sys32_d':'Άνοιγμα του φακέλου System32 των Windows',
       'reset':'Επαναφορά προεπιλογών','apply':'Εφαρμογή','close':'Κλείσιμο',
       'live_hint':'Πάτα Εφαρμογή για αποθήκευση',
       'show_hide':'Εμφάνιση & σειρά','drag_hint':'Σύρε το ☰ για αλλαγή σειράς',
       'always_last':'Πάντα τελευταίο (συνιστάται)',
       'manage_drives':'Δίσκοι','set_city':'Ορισμός πόλης',
       'refresh_rate':'Ανανέωση','language':'Γλώσσα',
       'lock_pos':'Κλείδωμα θέσης','reset_pos':'Επαναφορά θέσης',
       'startup':'Εκκίνηση με Windows','check_upd':'Έλεγχος ενημερώσεων',
       'theme':'Θέμα','size':'Μέγεθος','background':'Φόντο',
       'orientation':'Διάταξη','stacked':'Δύο σειρές',
       'sparklines':'Mini γραφήματα','on_taskbar':'Πάνω στη μπάρα',
       'tooltips':'Λεπτομέρειες (hover)','hide_fs':'Κρύψιμο όταν κάτι είναι σε πλήρη οθόνη',
       'quakes_on':'Ειδοποιήσεις σεισμών','sources':'Πηγές','felt_level':'Επίπεδο αίσθησης',
       'manual_loc':'Χειροκίνητη τοποθεσία','recent_evt':'Πρόσφατα συμβάντα',
       'donate':'Δωρεά','github':'Στο GitHub','store':'Microsoft Store',
       'website':'Ιστότοπος','version':'Έκδοση'},
 'es':{'title':'PulseDeck — Personalizar','general':'General','metrics':'Métricas',
       'appearance':'Apariencia','alerts':'Alertas','system':'Sistema','about':'Acerca de',
       'superuser':'Superuser',
       'reset':'Restablecer','apply':'Aplicar','close':'Cerrar',
       'live_hint':'Los cambios se aplican en vivo',
       'show_hide':'Mostrar y ordenar','drag_hint':'Arrastrar para reordenar',
       'always_last':'Siempre al final (recomendado)',
       'manage_drives':'Discos','set_city':'Establecer ciudad',
       'refresh_rate':'Frecuencia','language':'Idioma',
       'lock_pos':'Bloquear posición','reset_pos':'Restablecer posición',
       'startup':'Iniciar con Windows','check_upd':'Buscar actualizaciones',
       'theme':'Tema','size':'Tamaño','background':'Fondo',
       'orientation':'Orientación','stacked':'Dos filas',
       'sparklines':'Mini gráficos','on_taskbar':'En la barra',
       'tooltips':'Detalles al pasar',
       'quakes_on':'Alertas sísmicas','sources':'Fuentes','felt_level':'Nivel percibido',
       'manual_loc':'Ubicación manual','recent_evt':'Eventos recientes',
       'donate':'Donar','github':'Ver en GitHub','store':'Microsoft Store',
       'website':'Sitio web','version':'Versión'},
 'de':{'title':'PulseDeck — Anpassen','general':'Allgemein','metrics':'Werte',
       'appearance':'Aussehen','alerts':'Warnungen','system':'System','about':'Info',
       'superuser':'Superuser',
       'reset':'Standard wiederherstellen','apply':'Übernehmen','close':'Schließen',
       'live_hint':'Änderungen werden live übernommen',
       'show_hide':'Anzeigen & ordnen','drag_hint':'Ziehen zum Neuordnen',
       'always_last':'Immer zuletzt (empfohlen)',
       'manage_drives':'Laufwerke','set_city':'Stadt festlegen',
       'refresh_rate':'Aktualisierung','language':'Sprache',
       'lock_pos':'Position sperren','reset_pos':'Position zurücksetzen',
       'startup':'Mit Windows starten','check_upd':'Nach Updates suchen',
       'theme':'Design','size':'Größe','background':'Hintergrund',
       'orientation':'Ausrichtung','stacked':'Zwei Zeilen',
       'sparklines':'Mini-Diagramme','on_taskbar':'Auf Taskleiste',
       'tooltips':'Hover-Details',
       'quakes_on':'Erdbeben-Warnungen','sources':'Quellen','felt_level':'Spürbarkeit',
       'manual_loc':'Manueller Standort','recent_evt':'Letzte Ereignisse',
       'donate':'Spenden','github':'Auf GitHub','store':'Microsoft Store',
       'website':'Website','version':'Version'},
 'fr':{'title':'PulseDeck — Personnaliser','general':'Général','metrics':'Mesures',
       'appearance':'Apparence','alerts':'Alertes','system':'Système','about':'À propos',
       'superuser':'Superuser',
       'reset':'Réinitialiser','apply':'Appliquer','close':'Fermer',
       'live_hint':'Modifications appliquées en direct',
       'show_hide':'Afficher & ordonner','drag_hint':'Glisser pour réorganiser',
       'always_last':'Toujours en dernier (recommandé)',
       'manage_drives':'Disques','set_city':'Définir la ville',
       'refresh_rate':'Rafraîchissement','language':'Langue',
       'lock_pos':'Verrouiller la position','reset_pos':'Réinitialiser la position',
       'startup':'Démarrer avec Windows','check_upd':'Rechercher des MAJ',
       'theme':'Thème','size':'Taille','background':'Arrière-plan',
       'orientation':'Orientation','stacked':'Deux lignes',
       'sparklines':'Mini graphiques','on_taskbar':'Sur la barre',
       'tooltips':'Détails au survol',
       'quakes_on':'Alertes sismiques','sources':'Sources','felt_level':'Niveau perçu',
       'manual_loc':'Emplacement manuel','recent_evt':'Événements récents',
       'donate':'Faire un don','github':'Sur GitHub','store':'Microsoft Store',
       'website':'Site web','version':'Version'},
 'it':{'title':'PulseDeck — Personalizza','general':'Generale','metrics':'Misure',
       'appearance':'Aspetto','alerts':'Avvisi','system':'Sistema','about':'Info',
       'superuser':'Superuser',
       'reset':'Ripristina','apply':'Applica','close':'Chiudi',
       'live_hint':'Le modifiche si applicano in tempo reale',
       'show_hide':'Mostra e ordina','drag_hint':'Trascina per riordinare',
       'always_last':'Sempre per ultimo (consigliato)',
       'manage_drives':'Dischi','set_city':'Imposta città',
       'refresh_rate':'Aggiornamento','language':'Lingua',
       'lock_pos':'Blocca posizione','reset_pos':'Reimposta posizione',
       'startup':'Avvia con Windows','check_upd':'Cerca aggiornamenti',
       'theme':'Tema','size':'Dimensione','background':'Sfondo',
       'orientation':'Orientamento','stacked':'Due righe',
       'sparklines':'Mini grafici','on_taskbar':'Sulla barra',
       'tooltips':'Dettagli al passaggio',
       'quakes_on':'Avvisi sismici','sources':'Fonti','felt_level':'Livello percepito',
       'manual_loc':'Posizione manuale','recent_evt':'Eventi recenti',
       'donate':'Dona','github':'Su GitHub','store':'Microsoft Store',
       'website':'Sito web','version':'Versione'},
 'pt':{'title':'PulseDeck — Personalizar','general':'Geral','metrics':'Métricas',
       'appearance':'Aparência','alerts':'Alertas','system':'Sistema','about':'Sobre',
       'superuser':'Superuser',
       'reset':'Repor padrões','apply':'Aplicar','close':'Fechar',
       'live_hint':'Alterações aplicadas em tempo real',
       'show_hide':'Mostrar e ordenar','drag_hint':'Arrastar para reordenar',
       'always_last':'Sempre por último (recomendado)',
       'manage_drives':'Discos','set_city':'Definir cidade',
       'refresh_rate':'Atualização','language':'Idioma',
       'lock_pos':'Bloquear posição','reset_pos':'Repor posição',
       'startup':'Iniciar com o Windows','check_upd':'Procurar atualizações',
       'theme':'Tema','size':'Tamanho','background':'Fundo',
       'orientation':'Orientação','stacked':'Duas linhas',
       'sparklines':'Mini gráficos','on_taskbar':'Na barra',
       'tooltips':'Detalhes ao passar',
       'quakes_on':'Alertas sísmicos','sources':'Fontes','felt_level':'Nível percetível',
       'manual_loc':'Localização manual','recent_evt':'Eventos recentes',
       'donate':'Doar','github':'No GitHub','store':'Microsoft Store',
       'website':'Site','version':'Versão'},
 'ru':{'title':'PulseDeck — Настройка','general':'Общие','metrics':'Метрики',
       'appearance':'Внешний вид','alerts':'Уведомления','system':'Система','about':'О программе',
       'superuser':'Superuser',
       'reset':'Сбросить','apply':'Применить','close':'Закрыть',
       'live_hint':'Изменения применяются мгновенно',
       'show_hide':'Показать и упорядочить','drag_hint':'Перетащите для переупорядочивания',
       'always_last':'Всегда в конце (рекомендуется)',
       'manage_drives':'Диски','set_city':'Указать город',
       'refresh_rate':'Обновление','language':'Язык',
       'lock_pos':'Заблокировать позицию','reset_pos':'Сбросить позицию',
       'startup':'Запуск с Windows','check_upd':'Проверять обновления',
       'theme':'Тема','size':'Размер','background':'Фон',
       'orientation':'Ориентация','stacked':'Две строки',
       'sparklines':'Мини-графики','on_taskbar':'На панели',
       'tooltips':'Подсказки при наведении',
       'quakes_on':'Уведомления о землетрясениях','sources':'Источники','felt_level':'Уровень восприятия',
       'manual_loc':'Местоположение вручную','recent_evt':'Недавние события',
       'donate':'Поддержать','github':'На GitHub','store':'Microsoft Store',
       'website':'Сайт','version':'Версия'},
}
# v2.7 additions — merged into CUST_LABELS below to keep the blocks above tidy.
CUST_EXTRA = {
 'en':{'single_row':'Single row shows','row_percent':'Percent','row_detail':'Details (GHz/GB)',
       'loading_sys':'Loading system information…',
       'felt_near':'Recent felt events near you','no_felt':'No felt events recently.',
       'sys_mobo':'Motherboard','sys_monitor':'Monitor','sys_audio':'Audio',
       'sys_optical':'Optical drive','sys_storage':'Storage','sys_network':'Network',
       'sys_machine':'System','sys_battery':'Battery','sys_battreport':'Battery report','sys_drives':'Drives',
       'sys_security':'Security','sys_summary':'Summary','sys_advanced':'Advanced',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Copy all','copied':'Copied!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Alert radius (km)',
       'quake_dur':'Alert duration (min)'},
 'el':{'single_row':'Η μονή σειρά δείχνει','row_percent':'Ποσοστό','row_detail':'Λεπτομέρεια (GHz/GB)',
       'loading_sys':'Φόρτωση πληροφοριών συστήματος…',
       'felt_near':'Πρόσφατα αισθητά συμβάντα κοντά σου','no_felt':'Κανένα αισθητό συμβάν πρόσφατα.',
       'sys_mobo':'Μητρική','sys_monitor':'Οθόνη','sys_audio':'Ήχος',
       'sys_optical':'Οπτικός δίσκος','sys_storage':'Αποθήκευση','sys_network':'Δίκτυο',
       'sys_machine':'Σύστημα','sys_battery':'Μπαταρία','sys_battreport':'Αναφορά μπαταρίας','sys_drives':'Δίσκοι',
       'sys_security':'Ασφάλεια','sys_summary':'Σύνοψη','sys_advanced':'Προχωρημένα',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Αντιγραφή όλων','copied':'Αντιγράφηκε!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Ακτίνα ειδοποίησης (km)',
       'quake_dur':'Διάρκεια ειδοποίησης (λεπτά)'},
 'es':{'single_row':'La fila única muestra','row_percent':'Porcentaje','row_detail':'Detalles (GHz/GB)',
       'loading_sys':'Cargando información del sistema…',
       'felt_near':'Eventos sentidos cerca de ti','no_felt':'No hay eventos sentidos recientemente.',
       'sys_mobo':'Placa base','sys_monitor':'Monitor','sys_audio':'Audio',
       'sys_optical':'Unidad óptica','sys_storage':'Almacenamiento','sys_network':'Red',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Copiar todo','copied':'¡Copiado!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Radio de alerta (km)',
       'quake_dur':'Duración de alerta (min)'},
 'de':{'single_row':'Einzelne Zeile zeigt','row_percent':'Prozent','row_detail':'Details (GHz/GB)',
       'loading_sys':'Systeminformationen werden geladen…',
       'felt_near':'Spürbare Ereignisse in der Nähe','no_felt':'Keine spürbaren Ereignisse kürzlich.',
       'sys_mobo':'Hauptplatine','sys_monitor':'Monitor','sys_audio':'Audio',
       'sys_optical':'Optisches Laufwerk','sys_storage':'Speicher','sys_network':'Netzwerk',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Alles kopieren','copied':'Kopiert!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Warnradius (km)',
       'quake_dur':'Warndauer (Min.)'},
 'fr':{'single_row':'La ligne unique affiche','row_percent':'Pourcentage','row_detail':'Détails (GHz/Go)',
       'loading_sys':'Chargement des informations système…',
       'felt_near':'Événements ressentis près de vous','no_felt':'Aucun événement ressenti récemment.',
       'sys_mobo':'Carte mère','sys_monitor':'Écran','sys_audio':'Audio',
       'sys_optical':'Lecteur optique','sys_storage':'Stockage','sys_network':'Réseau',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Tout copier','copied':'Copié !',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Rayon d’alerte (km)',
       'quake_dur':'Durée d’alerte (min)'},
 'it':{'single_row':'La riga singola mostra','row_percent':'Percentuale','row_detail':'Dettagli (GHz/GB)',
       'loading_sys':'Caricamento informazioni di sistema…',
       'felt_near':'Eventi percepiti vicino a te','no_felt':'Nessun evento percepito di recente.',
       'sys_mobo':'Scheda madre','sys_monitor':'Monitor','sys_audio':'Audio',
       'sys_optical':'Unità ottica','sys_storage':'Archiviazione','sys_network':'Rete',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Copia tutto','copied':'Copiato!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Raggio di avviso (km)',
       'quake_dur':'Durata avviso (min)'},
 'pt':{'single_row':'A linha única mostra','row_percent':'Percentagem','row_detail':'Detalhes (GHz/GB)',
       'loading_sys':'A carregar informações do sistema…',
       'felt_near':'Eventos sentidos perto de si','no_felt':'Nenhum evento sentido recentemente.',
       'sys_mobo':'Placa-mãe','sys_monitor':'Monitor','sys_audio':'Áudio',
       'sys_optical':'Unidade ótica','sys_storage':'Armazenamento','sys_network':'Rede',
       'sys_windows':'Windows','sys_ram':'RAM','copy_all':'Copiar tudo','copied':'Copiado!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Raio de alerta (km)',
       'quake_dur':'Duração do alerta (min)'},
 'ru':{'single_row':'Одна строка показывает','row_percent':'Процент','row_detail':'Детали (ГГц/ГБ)',
       'loading_sys':'Загрузка сведений о системе…',
       'felt_near':'Недавние ощутимые события рядом','no_felt':'Недавно ощутимых событий нет.',
       'sys_mobo':'Материнская плата','sys_monitor':'Монитор','sys_audio':'Звук',
       'sys_optical':'Оптический привод','sys_storage':'Хранилище','sys_network':'Сеть',
       'sys_windows':'Windows','sys_ram':'ОЗУ','copy_all':'Копировать всё','copied':'Скопировано!',
       'paypal':'PayPal','revolut':'Revolut','quake_dist':'Радиус оповещения (км)',
       'quake_dur':'Длительность оповещения (мин)'},
}
for _lng, _d in CUST_EXTRA.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Bottleneck / live-performance labels (v2.8) ────────────────────────
# Component names (CPU/GPU/RAM/VRAM/Disk) stay as universal tech terms;
# only the surrounding phrases are localized.
BN_EXTRA = {
 'en':{'sys_perf':'Performance (live)','bn_label':'Limiting factor',
       'bn_idle':'Idle — system not under load',
       'bn_none':'Balanced — all components have headroom',
       'bn_cpu':'CPU-bound','bn_gpu':'GPU-bound','bn_ram':'RAM near full',
       'bn_vram':'VRAM near full','bn_disk':'Disk-bound (I/O)'},
 'el':{'sys_perf':'Επιδόσεις (ζωντανά)','bn_label':'Περιοριστικός παράγοντας',
       'bn_idle':'Σε αδράνεια — χωρίς φόρτο',
       'bn_none':'Ισορροπημένο — όλα έχουν περιθώριο',
       'bn_cpu':'Όριο CPU','bn_gpu':'Όριο GPU','bn_ram':'RAM σχεδόν πλήρης',
       'bn_vram':'VRAM σχεδόν πλήρης','bn_disk':'Όριο δίσκου (I/O)'},
 'es':{'sys_perf':'Rendimiento (en vivo)','bn_label':'Factor limitante',
       'bn_idle':'Inactivo — sin carga',
       'bn_none':'Equilibrado — todo tiene margen',
       'bn_cpu':'Límite de CPU','bn_gpu':'Límite de GPU','bn_ram':'RAM casi llena',
       'bn_vram':'VRAM casi llena','bn_disk':'Límite de disco (E/S)'},
 'de':{'sys_perf':'Leistung (live)','bn_label':'Begrenzender Faktor',
       'bn_idle':'Leerlauf — keine Last',
       'bn_none':'Ausgewogen — alle haben Reserven',
       'bn_cpu':'CPU-limitiert','bn_gpu':'GPU-limitiert','bn_ram':'RAM fast voll',
       'bn_vram':'VRAM fast voll','bn_disk':'Datenträger-limitiert (E/A)'},
 'fr':{'sys_perf':'Performances (en direct)','bn_label':'Facteur limitant',
       'bn_idle':'Inactif — aucune charge',
       'bn_none':'Équilibré — tout a de la marge',
       'bn_cpu':'Limité par le CPU','bn_gpu':'Limité par le GPU','bn_ram':'RAM presque pleine',
       'bn_vram':'VRAM presque pleine','bn_disk':'Limité par le disque (E/S)'},
 'it':{'sys_perf':'Prestazioni (live)','bn_label':'Fattore limitante',
       'bn_idle':'Inattivo — nessun carico',
       'bn_none':'Bilanciato — tutto ha margine',
       'bn_cpu':'Limite CPU','bn_gpu':'Limite GPU','bn_ram':'RAM quasi piena',
       'bn_vram':'VRAM quasi piena','bn_disk':'Limite disco (I/O)'},
 'pt':{'sys_perf':'Desempenho (ao vivo)','bn_label':'Fator limitante',
       'bn_idle':'Inativo — sem carga',
       'bn_none':'Equilibrado — tudo com margem',
       'bn_cpu':'Limite de CPU','bn_gpu':'Limite de GPU','bn_ram':'RAM quase cheia',
       'bn_vram':'VRAM quase cheia','bn_disk':'Limite de disco (E/S)'},
 'ru':{'sys_perf':'Производительность (вживую)','bn_label':'Ограничивающий фактор',
       'bn_idle':'Простой — нет нагрузки',
       'bn_none':'Сбалансировано — есть запас',
       'bn_cpu':'Упор в CPU','bn_gpu':'Упор в GPU','bn_ram':'ОЗУ почти заполнена',
       'bn_vram':'VRAM почти заполнена','bn_disk':'Упор в диск (I/O)'},
}
for _lng, _d in BN_EXTRA.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Tools tab labels (v2.8) ────────────────────────────────────────────
TOOL_I18N = {
 'en':{'tools':'Tools','tools_sub':'Shortcuts to built-in Windows tools',
       'cat_cleanup':'Cleanup & Storage','cat_diag':'Diagnostics & Health',
       'cat_perf':'Performance & Power','cat_net':'Network','cat_sys':'System & Security',
       't_diskcleanup':'Disk Cleanup','t_storage':'Storage settings','t_optimize':'Optimize drives',
       't_apps':'Apps & uninstall','t_tempfolder':'Open Temp folder','t_cleartemp':'Clear Temp files',
       't_recyclebin':'Empty Recycle Bin','t_ramcheck':'Memory check (RAM)','t_taskmgr':'Task Manager',
       't_resmon':'Resource Monitor','t_msinfo':'System Information','t_reliability':'Reliability Monitor',
       't_dxdiag':'DirectX Diagnostics','t_power':'Power options','t_startup':'Startup apps',
       't_visualfx':'Visual effects','t_graphics':'Graphics settings','t_netstatus':'Network status',
       't_adapters':'Network adapters','t_flushdns':'Flush DNS cache','t_update':'Windows Update',
       't_security':'Windows Security','t_restore':'System Restore','t_devmgr':'Device Manager',
       'cf_yes':'Yes','cf_no':'Cancel',
       'cf_temp':'Delete temporary files? In-use files are skipped.',
       'cf_bin':'Empty the Recycle Bin? Its contents are permanently deleted.',
       'cf_temp_title':'Delete temporary files?',
       'cf_temp_body':'Temporary files (%TEMP%) will be deleted. Files currently in use are skipped automatically.',
       'cf_bin_title':'Empty the Recycle Bin?',
       'cf_bin_body':'The Recycle Bin on all drives will be emptied. Its contents are permanently deleted.',
       'cf_delete':'Delete','cf_empty_bin':'Empty bin',
       'cf_freed':'will be freed','cf_files':'files',
       'cf_irreversible':'This cannot be undone.',
       'cf_kbd':'Esc = Cancel · Enter does not delete','cf_scanning':'Scanning…',
       'tt_dns':'DNS cache flushed ✓','tt_temp':'Temp cleared — {n} freed ✓',
       'tt_bin':'Recycle Bin emptied ✓','tt_open':'Opening…'},
 'el':{'tools':'Εργαλεία','tools_sub':'Συντομεύσεις σε ενσωματωμένα εργαλεία των Windows',
       'cat_cleanup':'Καθαρισμός & Χώρος','cat_diag':'Διαγνωστικά & Υγεία',
       'cat_perf':'Επιδόσεις & Ισχύς','cat_net':'Δίκτυο','cat_sys':'Σύστημα & Ασφάλεια',
       't_diskcleanup':'Καθαρισμός δίσκου','t_storage':'Ρυθμίσεις αποθήκευσης','t_optimize':'Βελτιστοποίηση δίσκων',
       't_apps':'Εφαρμογές & απεγκατάσταση','t_tempfolder':'Άνοιγμα φακέλου Temp','t_cleartemp':'Καθαρισμός Temp',
       't_recyclebin':'Άδειασμα Κάδου','t_ramcheck':'Έλεγχος μνήμης (RAM)','t_taskmgr':'Διαχείριση εργασιών',
       't_resmon':'Παρακολούθηση πόρων','t_msinfo':'Πληροφορίες συστήματος','t_reliability':'Παρακολούθηση αξιοπιστίας',
       't_dxdiag':'Διαγνωστικά DirectX','t_power':'Επιλογές ενέργειας','t_startup':'Εφαρμογές εκκίνησης',
       't_visualfx':'Οπτικά εφέ','t_graphics':'Ρυθμίσεις γραφικών','t_netstatus':'Κατάσταση δικτύου',
       't_adapters':'Προσαρμογείς δικτύου','t_flushdns':'Καθαρισμός DNS','t_update':'Windows Update',
       't_security':'Ασφάλεια των Windows','t_restore':'Επαναφορά συστήματος','t_devmgr':'Διαχείριση συσκευών',
       'cf_yes':'Ναι','cf_no':'Άκυρο',
       'cf_temp':'Διαγραφή προσωρινών αρχείων; Τα αρχεία σε χρήση παραλείπονται.',
       'cf_bin':'Άδειασμα του Κάδου Ανακύκλωσης; Τα περιεχόμενα διαγράφονται οριστικά.',
       'cf_temp_title':'Διαγραφή προσωρινών αρχείων;',
       'cf_temp_body':'Θα διαγραφούν τα προσωρινά αρχεία (%TEMP%). Όσα χρησιμοποιούνται αυτή τη στιγμή παραλείπονται αυτόματα.',
       'cf_bin_title':'Άδειασμα του Κάδου Ανακύκλωσης;',
       'cf_bin_body':'Θα αδειάσει ο Κάδος σε όλους τους δίσκους. Τα περιεχόμενα διαγράφονται οριστικά.',
       'cf_delete':'Διαγραφή','cf_empty_bin':'Άδειασμα κάδου',
       'cf_freed':'θα ελευθερωθούν','cf_files':'αρχεία',
       'cf_irreversible':'Δεν αναιρείται.',
       'cf_kbd':'Esc = Άκυρο · το Enter δεν διαγράφει','cf_scanning':'Σκανάρισμα…',
       'tt_dns':'Η μνήμη DNS καθαρίστηκε ✓','tt_temp':'Καθαρίστηκαν τα Temp — {n} ✓',
       'tt_bin':'Ο Κάδος άδειασε ✓','tt_open':'Άνοιγμα…'},
 'es':{'tools':'Herramientas','tools_sub':'Accesos directos a herramientas de Windows',
       'cat_cleanup':'Limpieza y almacenamiento','cat_diag':'Diagnóstico y estado',
       'cat_perf':'Rendimiento y energía','cat_net':'Red','cat_sys':'Sistema y seguridad',
       't_diskcleanup':'Liberador de espacio','t_storage':'Ajustes de almacenamiento','t_optimize':'Optimizar unidades',
       't_apps':'Aplicaciones y desinstalar','t_tempfolder':'Abrir carpeta Temp','t_cleartemp':'Limpiar archivos Temp',
       't_recyclebin':'Vaciar papelera','t_ramcheck':'Prueba de memoria (RAM)','t_taskmgr':'Administrador de tareas',
       't_resmon':'Monitor de recursos','t_msinfo':'Información del sistema','t_reliability':'Monitor de confiabilidad',
       't_dxdiag':'Diagnóstico DirectX','t_power':'Opciones de energía','t_startup':'Apps de inicio',
       't_visualfx':'Efectos visuales','t_graphics':'Configuración de gráficos','t_netstatus':'Estado de la red',
       't_adapters':'Adaptadores de red','t_flushdns':'Vaciar caché DNS','t_update':'Windows Update',
       't_security':'Seguridad de Windows','t_restore':'Restaurar sistema','t_devmgr':'Administrador de dispositivos',
       'cf_yes':'Sí','cf_no':'Cancelar',
       'cf_temp':'¿Eliminar archivos temporales? Se omiten los archivos en uso.',
       'cf_bin':'¿Vaciar la papelera? Su contenido se elimina permanentemente.',
       'cf_temp_title':'¿Eliminar archivos temporales?',
       'cf_temp_body':'Se eliminarán los archivos temporales (%TEMP%). Los que estén en uso se omiten automáticamente.',
       'cf_bin_title':'¿Vaciar la papelera?',
       'cf_bin_body':'Se vaciará la papelera en todas las unidades. Su contenido se elimina permanentemente.',
       'cf_delete':'Eliminar','cf_empty_bin':'Vaciar papelera',
       'cf_freed':'se liberarán','cf_files':'archivos',
       'cf_irreversible':'No se puede deshacer.',
       'cf_kbd':'Esc = Cancelar · Enter no elimina','cf_scanning':'Analizando…',
       'tt_dns':'Caché DNS vaciada ✓','tt_temp':'Temp limpiado — {n} ✓',
       'tt_bin':'Papelera vaciada ✓','tt_open':'Abriendo…'},
 'de':{'tools':'Werkzeuge','tools_sub':'Verknüpfungen zu integrierten Windows-Tools',
       'cat_cleanup':'Bereinigung & Speicher','cat_diag':'Diagnose & Zustand',
       'cat_perf':'Leistung & Energie','cat_net':'Netzwerk','cat_sys':'System & Sicherheit',
       't_diskcleanup':'Datenträgerbereinigung','t_storage':'Speichereinstellungen','t_optimize':'Laufwerke optimieren',
       't_apps':'Apps & Deinstallation','t_tempfolder':'Temp-Ordner öffnen','t_cleartemp':'Temp-Dateien löschen',
       't_recyclebin':'Papierkorb leeren','t_ramcheck':'Speichertest (RAM)','t_taskmgr':'Task-Manager',
       't_resmon':'Ressourcenmonitor','t_msinfo':'Systeminformationen','t_reliability':'Zuverlässigkeitsverlauf',
       't_dxdiag':'DirectX-Diagnose','t_power':'Energieoptionen','t_startup':'Autostart-Apps',
       't_visualfx':'Visuelle Effekte','t_graphics':'Grafikeinstellungen','t_netstatus':'Netzwerkstatus',
       't_adapters':'Netzwerkadapter','t_flushdns':'DNS-Cache leeren','t_update':'Windows Update',
       't_security':'Windows-Sicherheit','t_restore':'Systemwiederherstellung','t_devmgr':'Geräte-Manager',
       'cf_yes':'Ja','cf_no':'Abbrechen',
       'cf_temp':'Temporäre Dateien löschen? Dateien in Verwendung werden übersprungen.',
       'cf_bin':'Papierkorb leeren? Der Inhalt wird endgültig gelöscht.',
       'cf_temp_title':'Temporäre Dateien löschen?',
       'cf_temp_body':'Temporäre Dateien (%TEMP%) werden gelöscht. Dateien in Verwendung werden automatisch übersprungen.',
       'cf_bin_title':'Papierkorb leeren?',
       'cf_bin_body':'Der Papierkorb auf allen Laufwerken wird geleert. Sein Inhalt wird endgültig gelöscht.',
       'cf_delete':'Löschen','cf_empty_bin':'Papierkorb leeren',
       'cf_freed':'werden frei','cf_files':'Dateien',
       'cf_irreversible':'Das kann nicht rückgängig gemacht werden.',
       'cf_kbd':'Esc = Abbrechen · Enter löscht nicht','cf_scanning':'Wird geprüft…',
       'tt_dns':'DNS-Cache geleert ✓','tt_temp':'Temp geleert — {n} ✓',
       'tt_bin':'Papierkorb geleert ✓','tt_open':'Wird geöffnet…'},
 'fr':{'tools':'Outils','tools_sub':'Raccourcis vers les outils intégrés de Windows',
       'cat_cleanup':'Nettoyage & stockage','cat_diag':'Diagnostic & état',
       'cat_perf':'Performances & alimentation','cat_net':'Réseau','cat_sys':'Système & sécurité',
       't_diskcleanup':'Nettoyage de disque','t_storage':'Paramètres de stockage','t_optimize':'Optimiser les lecteurs',
       't_apps':'Applications & désinstaller','t_tempfolder':'Ouvrir le dossier Temp','t_cleartemp':'Effacer les fichiers Temp',
       't_recyclebin':'Vider la corbeille','t_ramcheck':'Test mémoire (RAM)','t_taskmgr':'Gestionnaire des tâches',
       't_resmon':'Moniteur de ressources','t_msinfo':'Informations système','t_reliability':'Moniteur de fiabilité',
       't_dxdiag':'Diagnostic DirectX','t_power':'Options d’alimentation','t_startup':'Applications de démarrage',
       't_visualfx':'Effets visuels','t_graphics':'Paramètres graphiques','t_netstatus':'État du réseau',
       't_adapters':'Cartes réseau','t_flushdns':'Vider le cache DNS','t_update':'Windows Update',
       't_security':'Sécurité Windows','t_restore':'Restauration du système','t_devmgr':'Gestionnaire de périphériques',
       'cf_yes':'Oui','cf_no':'Annuler',
       'cf_temp':'Supprimer les fichiers temporaires ? Les fichiers en cours d’utilisation sont ignorés.',
       'cf_bin':'Vider la corbeille ? Son contenu est supprimé définitivement.',
       'cf_temp_title':'Supprimer les fichiers temporaires ?',
       'cf_temp_body':'Les fichiers temporaires (%TEMP%) seront supprimés. Ceux en cours d’utilisation sont ignorés automatiquement.',
       'cf_bin_title':'Vider la corbeille ?',
       'cf_bin_body':'La corbeille de tous les lecteurs sera vidée. Son contenu est supprimé définitivement.',
       'cf_delete':'Supprimer','cf_empty_bin':'Vider la corbeille',
       'cf_freed':'seront libérés','cf_files':'fichiers',
       'cf_irreversible':'Action irréversible.',
       'cf_kbd':'Échap = Annuler · Entrée ne supprime pas','cf_scanning':'Analyse…',
       'tt_dns':'Cache DNS vidé ✓','tt_temp':'Temp nettoyé — {n} ✓',
       'tt_bin':'Corbeille vidée ✓','tt_open':'Ouverture…'},
 'it':{'tools':'Strumenti','tools_sub':'Scorciatoie agli strumenti integrati di Windows',
       'cat_cleanup':'Pulizia e archiviazione','cat_diag':'Diagnostica e stato',
       'cat_perf':'Prestazioni e alimentazione','cat_net':'Rete','cat_sys':'Sistema e sicurezza',
       't_diskcleanup':'Pulizia disco','t_storage':'Impostazioni archiviazione','t_optimize':'Ottimizza unità',
       't_apps':'App e disinstalla','t_tempfolder':'Apri cartella Temp','t_cleartemp':'Pulisci file Temp',
       't_recyclebin':'Svuota cestino','t_ramcheck':'Test memoria (RAM)','t_taskmgr':'Gestione attività',
       't_resmon':'Monitor risorse','t_msinfo':'Informazioni di sistema','t_reliability':'Monitor affidabilità',
       't_dxdiag':'Diagnostica DirectX','t_power':'Opzioni risparmio energia','t_startup':'App all’avvio',
       't_visualfx':'Effetti visivi','t_graphics':'Impostazioni grafica','t_netstatus':'Stato della rete',
       't_adapters':'Schede di rete','t_flushdns':'Svuota cache DNS','t_update':'Windows Update',
       't_security':'Sicurezza di Windows','t_restore':'Ripristino configurazione','t_devmgr':'Gestione dispositivi',
       'cf_yes':'Sì','cf_no':'Annulla',
       'cf_temp':'Eliminare i file temporanei? I file in uso vengono ignorati.',
       'cf_bin':'Svuotare il cestino? Il contenuto viene eliminato definitivamente.',
       'cf_temp_title':'Eliminare i file temporanei?',
       'cf_temp_body':'I file temporanei (%TEMP%) verranno eliminati. Quelli in uso vengono ignorati automaticamente.',
       'cf_bin_title':'Svuotare il cestino?',
       'cf_bin_body':'Il cestino di tutte le unità verrà svuotato. Il contenuto viene eliminato definitivamente.',
       'cf_delete':'Elimina','cf_empty_bin':'Svuota cestino',
       'cf_freed':'verranno liberati','cf_files':'file',
       'cf_irreversible':'Non è reversibile.',
       'cf_kbd':'Esc = Annulla · Invio non elimina','cf_scanning':'Analisi…',
       'tt_dns':'Cache DNS svuotata ✓','tt_temp':'Temp pulito — {n} ✓',
       'tt_bin':'Cestino svuotato ✓','tt_open':'Apertura…'},
 'pt':{'tools':'Ferramentas','tools_sub':'Atalhos para ferramentas integradas do Windows',
       'cat_cleanup':'Limpeza e armazenamento','cat_diag':'Diagnóstico e estado',
       'cat_perf':'Desempenho e energia','cat_net':'Rede','cat_sys':'Sistema e segurança',
       't_diskcleanup':'Limpeza de disco','t_storage':'Definições de armazenamento','t_optimize':'Otimizar unidades',
       't_apps':'Aplicações e desinstalar','t_tempfolder':'Abrir pasta Temp','t_cleartemp':'Limpar ficheiros Temp',
       't_recyclebin':'Esvaziar reciclagem','t_ramcheck':'Teste de memória (RAM)','t_taskmgr':'Gestor de tarefas',
       't_resmon':'Monitor de recursos','t_msinfo':'Informações do sistema','t_reliability':'Monitor de fiabilidade',
       't_dxdiag':'Diagnóstico DirectX','t_power':'Opções de energia','t_startup':'Apps de arranque',
       't_visualfx':'Efeitos visuais','t_graphics':'Definições de gráficos','t_netstatus':'Estado da rede',
       't_adapters':'Placas de rede','t_flushdns':'Limpar cache DNS','t_update':'Windows Update',
       't_security':'Segurança do Windows','t_restore':'Restauro do sistema','t_devmgr':'Gestor de dispositivos',
       'cf_yes':'Sim','cf_no':'Cancelar',
       'cf_temp':'Eliminar ficheiros temporários? Os ficheiros em uso são ignorados.',
       'cf_bin':'Esvaziar a reciclagem? O conteúdo é eliminado permanentemente.',
       'cf_temp_title':'Eliminar ficheiros temporários?',
       'cf_temp_body':'Os ficheiros temporários (%TEMP%) serão eliminados. Os que estiverem em uso são ignorados automaticamente.',
       'cf_bin_title':'Esvaziar a reciclagem?',
       'cf_bin_body':'A reciclagem de todas as unidades será esvaziada. O conteúdo é eliminado permanentemente.',
       'cf_delete':'Eliminar','cf_empty_bin':'Esvaziar reciclagem',
       'cf_freed':'serão libertados','cf_files':'ficheiros',
       'cf_irreversible':'Não pode ser anulado.',
       'cf_kbd':'Esc = Cancelar · Enter não elimina','cf_scanning':'A analisar…',
       'tt_dns':'Cache DNS limpa ✓','tt_temp':'Temp limpo — {n} ✓',
       'tt_bin':'Reciclagem esvaziada ✓','tt_open':'A abrir…'},
 'ru':{'tools':'Инструменты','tools_sub':'Ярлыки к встроенным средствам Windows',
       'cat_cleanup':'Очистка и хранилище','cat_diag':'Диагностика и состояние',
       'cat_perf':'Производительность и питание','cat_net':'Сеть','cat_sys':'Система и безопасность',
       't_diskcleanup':'Очистка диска','t_storage':'Параметры хранилища','t_optimize':'Оптимизация дисков',
       't_apps':'Приложения и удаление','t_tempfolder':'Открыть папку Temp','t_cleartemp':'Очистить файлы Temp',
       't_recyclebin':'Очистить корзину','t_ramcheck':'Проверка памяти (RAM)','t_taskmgr':'Диспетчер задач',
       't_resmon':'Монитор ресурсов','t_msinfo':'Сведения о системе','t_reliability':'Монитор стабильности',
       't_dxdiag':'Средство DirectX','t_power':'Электропитание','t_startup':'Автозагрузка',
       't_visualfx':'Визуальные эффекты','t_graphics':'Параметры графики','t_netstatus':'Состояние сети',
       't_adapters':'Сетевые адаптеры','t_flushdns':'Очистить кэш DNS','t_update':'Центр обновления',
       't_security':'Безопасность Windows','t_restore':'Восстановление системы','t_devmgr':'Диспетчер устройств',
       'cf_yes':'Да','cf_no':'Отмена',
       'cf_temp':'Удалить временные файлы? Используемые файлы пропускаются.',
       'cf_bin':'Очистить корзину? Содержимое удаляется безвозвратно.',
       'cf_temp_title':'Удалить временные файлы?',
       'cf_temp_body':'Временные файлы (%TEMP%) будут удалены. Используемые файлы пропускаются автоматически.',
       'cf_bin_title':'Очистить корзину?',
       'cf_bin_body':'Корзина на всех дисках будет очищена. Содержимое удаляется безвозвратно.',
       'cf_delete':'Удалить','cf_empty_bin':'Очистить корзину',
       'cf_freed':'освободится','cf_files':'файлов',
       'cf_irreversible':'Это нельзя отменить.',
       'cf_kbd':'Esc = Отмена · Enter не удаляет','cf_scanning':'Сканирование…',
       'tt_dns':'Кэш DNS очищен ✓','tt_temp':'Temp очищен — {n} ✓',
       'tt_bin':'Корзина очищена ✓','tt_open':'Открытие…'},
}
for _lng, _d in TOOL_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Tools search + Uptime labels (v2.8) ────────────────────────────────
EXTRA_28 = {
 'en':{'tool_search':'Search tools…','no_match':'No matching tools',
       'sys_uptime':'Uptime','sys_booted':'Booted'},
 'el':{'tool_search':'Αναζήτηση εργαλείων…','no_match':'Κανένα εργαλείο',
       'sys_uptime':'Χρόνος λειτουργίας','sys_booted':'Εκκίνηση'},
 'es':{'tool_search':'Buscar herramientas…','no_match':'Sin coincidencias',
       'sys_uptime':'Tiempo activo','sys_booted':'Iniciado'},
 'de':{'tool_search':'Werkzeuge suchen…','no_match':'Keine Treffer',
       'sys_uptime':'Betriebszeit','sys_booted':'Gestartet'},
 'fr':{'tool_search':'Rechercher des outils…','no_match':'Aucun outil',
       'sys_uptime':'Temps de fonctionnement','sys_booted':'Démarré'},
 'it':{'tool_search':'Cerca strumenti…','no_match':'Nessuno strumento',
       'sys_uptime':'Tempo di attività','sys_booted':'Avviato'},
 'pt':{'tool_search':'Procurar ferramentas…','no_match':'Nenhuma ferramenta',
       'sys_uptime':'Tempo ativo','sys_booted':'Iniciado'},
 'ru':{'tool_search':'Поиск инструментов…','no_match':'Ничего не найдено',
       'sys_uptime':'Время работы','sys_booted':'Запуск'},
}
for _lng, _d in EXTRA_28.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Tools layout toggle labels (v2.8) ──────────────────────────────────
LAYOUT_I18N = {
 'en':{'view_list':'List','view_grid':'Tiles'},
 'el':{'view_list':'Λίστα','view_grid':'Πλακίδια'},
 'es':{'view_list':'Lista','view_grid':'Mosaico'},
 'de':{'view_list':'Liste','view_grid':'Kacheln'},
 'fr':{'view_list':'Liste','view_grid':'Tuiles'},
 'it':{'view_list':'Elenco','view_grid':'Riquadri'},
 'pt':{'view_list':'Lista','view_grid':'Mosaicos'},
 'ru':{'view_list':'Список','view_grid':'Плитки'},
}
for _lng, _d in LAYOUT_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Startup Manager tab labels (v2.10) ─────────────────────────────────
STARTUP_I18N = {
 'en':{'t_startuplist':'Startup manager','startup_title':'Startup Manager',
       'startup_sub':'Apps and services that launch when Windows starts',
       'startup_empty':'No startup entries found.','startup_disable':'Disable',
       'startup_admin':'Needs admin','startup_missing':'Target not found',
       'startup_confirm':'Remove "{}" from startup? You can always re-add it later.',
       'startup_removed':'Removed from startup ✓','startup_refresh':'Refresh',
       'startup_src_folder':'Startup folder','startup_src_common':'Common Startup folder',
       'startup_count':'{} apps start with Windows'},
 'el':{'t_startuplist':'Διαχείριση εκκίνησης','startup_title':'Διαχείριση Εκκίνησης',
       'startup_sub':'Εφαρμογές και υπηρεσίες που ξεκινούν μαζί με τα Windows',
       'startup_empty':'Δεν βρέθηκαν καταχωρήσεις εκκίνησης.','startup_disable':'Απενεργοποίηση',
       'startup_admin':'Χρειάζεται admin','startup_missing':'Ο στόχος δεν βρέθηκε',
       'startup_confirm':'Αφαίρεση του «{}» από την εκκίνηση; Μπορείς πάντα να το ξαναπροσθέσεις.',
       'startup_removed':'Αφαιρέθηκε από την εκκίνηση ✓','startup_refresh':'Ανανέωση',
       'startup_src_folder':'Φάκελος εκκίνησης','startup_src_common':'Κοινός φάκελος εκκίνησης',
       'startup_count':'{} εφαρμογές ξεκινούν με τα Windows'},
 'es':{'t_startuplist':'Gestor de inicio','startup_title':'Gestor de Inicio',
       'startup_sub':'Apps y servicios que se inician con Windows',
       'startup_empty':'No se encontraron entradas de inicio.','startup_disable':'Desactivar',
       'startup_admin':'Requiere admin','startup_missing':'Destino no encontrado',
       'startup_confirm':'¿Quitar "{}" del inicio? Siempre puedes volver a añadirlo.',
       'startup_removed':'Eliminado del inicio ✓','startup_refresh':'Actualizar',
       'startup_src_folder':'Carpeta de inicio','startup_src_common':'Carpeta de inicio común',
       'startup_count':'{} apps se inician con Windows'},
 'de':{'t_startuplist':'Autostart-Verwaltung','startup_title':'Autostart-Verwaltung',
       'startup_sub':'Apps und Dienste, die mit Windows starten',
       'startup_empty':'Keine Autostart-Einträge gefunden.','startup_disable':'Deaktivieren',
       'startup_admin':'Admin erforderlich','startup_missing':'Ziel nicht gefunden',
       'startup_confirm':'"{}" aus dem Autostart entfernen? Du kannst es jederzeit wieder hinzufügen.',
       'startup_removed':'Aus dem Autostart entfernt ✓','startup_refresh':'Aktualisieren',
       'startup_src_folder':'Autostart-Ordner','startup_src_common':'Gemeinsamer Autostart-Ordner',
       'startup_count':'{} Apps starten mit Windows'},
 'fr':{'t_startuplist':'Gestionnaire de démarrage','startup_title':'Gestionnaire de Démarrage',
       'startup_sub':'Applications et services lancés au démarrage de Windows',
       'startup_empty':'Aucune entrée de démarrage trouvée.','startup_disable':'Désactiver',
       'startup_admin':'Admin requis','startup_missing':'Cible introuvable',
       'startup_confirm':'Retirer « {} » du démarrage ? Vous pouvez toujours le rajouter.',
       'startup_removed':'Retiré du démarrage ✓','startup_refresh':'Actualiser',
       'startup_src_folder':'Dossier de démarrage','startup_src_common':'Dossier de démarrage commun',
       'startup_count':'{} applications démarrent avec Windows'},
 'it':{'t_startuplist':'Gestione avvio','startup_title':'Gestione Avvio',
       'startup_sub':'App e servizi avviati con Windows',
       'startup_empty':'Nessuna voce di avvio trovata.','startup_disable':'Disattiva',
       'startup_admin':'Richiede admin','startup_missing':'Destinazione non trovata',
       'startup_confirm':'Rimuovere "{}" dall\'avvio? Puoi sempre riaggiungerlo.',
       'startup_removed':'Rimosso dall\'avvio ✓','startup_refresh':'Aggiorna',
       'startup_src_folder':'Cartella di avvio','startup_src_common':'Cartella di avvio comune',
       'startup_count':'{} app si avviano con Windows'},
 'pt':{'t_startuplist':'Gestor de arranque','startup_title':'Gestor de Arranque',
       'startup_sub':'Apps e serviços que arrancam com o Windows',
       'startup_empty':'Nenhuma entrada de arranque encontrada.','startup_disable':'Desativar',
       'startup_admin':'Requer admin','startup_missing':'Destino não encontrado',
       'startup_confirm':'Remover "{}" do arranque? Pode voltar a adicioná-lo depois.',
       'startup_removed':'Removido do arranque ✓','startup_refresh':'Atualizar',
       'startup_src_folder':'Pasta de arranque','startup_src_common':'Pasta de arranque comum',
       'startup_count':'{} apps arrancam com o Windows'},
 'ru':{'t_startuplist':'Диспетчер автозагрузки','startup_title':'Диспетчер Автозагрузки',
       'startup_sub':'Приложения и службы, запускаемые с Windows',
       'startup_empty':'Записи автозагрузки не найдены.','startup_disable':'Отключить',
       'startup_admin':'Нужны права администратора','startup_missing':'Цель не найдена',
       'startup_confirm':'Удалить «{}» из автозагрузки? Вы всегда можете добавить снова.',
       'startup_removed':'Удалено из автозагрузки ✓','startup_refresh':'Обновить',
       'startup_src_folder':'Папка автозагрузки','startup_src_common':'Общая папка автозагрузки',
       'startup_count':'{} приложений запускаются с Windows'},
}
for _lng, _d in STARTUP_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── DNS Boost tab labels (v2.8) ────────────────────────────────────────
DNS_I18N = {
 'en':{'dns':'DNS','dns_sub':'Find the fastest DNS for your connection',
       'dns_find':'Find fastest DNS','dns_again':'Test again','dns_testing':'Testing…',
       'dns_best':'Fastest','dns_copy':'Copy','dns_copied':'Copied ✓',
       'dns_opennet':'Open network settings','dns_no_ipv6':'IPv6 not available here',
       'dns_howto':'To change: open network settings → your adapter → DNS, then paste the address.'},
 'el':{'dns':'DNS','dns_sub':'Βρες το γρηγορότερο DNS για τη σύνδεσή σου',
       'dns_find':'Εύρεση γρηγορότερου DNS','dns_again':'Ξανά','dns_testing':'Έλεγχος…',
       'dns_best':'Γρηγορότερο','dns_copy':'Αντιγραφή','dns_copied':'Αντιγράφηκε ✓',
       'dns_opennet':'Άνοιγμα ρυθμίσεων δικτύου','dns_no_ipv6':'Το IPv6 δεν είναι διαθέσιμο',
       'dns_howto':'Για αλλαγή: ρυθμίσεις δικτύου → προσαρμογέας → DNS, και επικόλλησε τη διεύθυνση.'},
 'es':{'dns':'DNS','dns_sub':'Encuentra el DNS más rápido para tu conexión',
       'dns_find':'Buscar DNS más rápido','dns_again':'Repetir','dns_testing':'Probando…',
       'dns_best':'Más rápido','dns_copy':'Copiar','dns_copied':'Copiado ✓',
       'dns_opennet':'Abrir configuración de red','dns_no_ipv6':'IPv6 no disponible',
       'dns_howto':'Para cambiar: configuración de red → adaptador → DNS, y pega la dirección.'},
 'de':{'dns':'DNS','dns_sub':'Finde das schnellste DNS für deine Verbindung',
       'dns_find':'Schnellstes DNS finden','dns_again':'Erneut','dns_testing':'Test läuft…',
       'dns_best':'Schnellstes','dns_copy':'Kopieren','dns_copied':'Kopiert ✓',
       'dns_opennet':'Netzwerkeinstellungen öffnen','dns_no_ipv6':'IPv6 nicht verfügbar',
       'dns_howto':'Zum Ändern: Netzwerkeinstellungen → Adapter → DNS, Adresse einfügen.'},
 'fr':{'dns':'DNS','dns_sub':'Trouvez le DNS le plus rapide pour votre connexion',
       'dns_find':'Trouver le DNS le plus rapide','dns_again':'Relancer','dns_testing':'Test…',
       'dns_best':'Le plus rapide','dns_copy':'Copier','dns_copied':'Copié ✓',
       'dns_opennet':'Ouvrir les paramètres réseau','dns_no_ipv6':'IPv6 indisponible',
       'dns_howto':'Pour changer : paramètres réseau → carte → DNS, puis collez l’adresse.'},
 'it':{'dns':'DNS','dns_sub':'Trova il DNS più veloce per la tua connessione',
       'dns_find':'Trova DNS più veloce','dns_again':'Riprova','dns_testing':'Test…',
       'dns_best':'Più veloce','dns_copy':'Copia','dns_copied':'Copiato ✓',
       'dns_opennet':'Apri impostazioni di rete','dns_no_ipv6':'IPv6 non disponibile',
       'dns_howto':'Per cambiare: impostazioni di rete → scheda → DNS, e incolla l’indirizzo.'},
 'pt':{'dns':'DNS','dns_sub':'Encontra o DNS mais rápido para a tua ligação',
       'dns_find':'Encontrar DNS mais rápido','dns_again':'Repetir','dns_testing':'A testar…',
       'dns_best':'Mais rápido','dns_copy':'Copiar','dns_copied':'Copiado ✓',
       'dns_opennet':'Abrir definições de rede','dns_no_ipv6':'IPv6 indisponível',
       'dns_howto':'Para mudar: definições de rede → adaptador → DNS, e cola o endereço.'},
 'ru':{'dns':'DNS','dns_sub':'Найдите самый быстрый DNS для вашего подключения',
       'dns_find':'Найти быстрый DNS','dns_again':'Заново','dns_testing':'Проверка…',
       'dns_best':'Быстрейший','dns_copy':'Копировать','dns_copied':'Скопировано ✓',
       'dns_opennet':'Открыть параметры сети','dns_no_ipv6':'IPv6 недоступен',
       'dns_howto':'Чтобы сменить: параметры сети → адаптер → DNS, вставьте адрес.'},
}
for _lng, _d in DNS_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)
# "DNS Boost" tool label is the same brand term in every language
for _lng in CUST_LABELS:
    CUST_LABELS[_lng]['t_dnsboost'] = 'DNS Boost'
# "Current" (the machine's current DNS, shown for comparison)
_DNS_CUR = {'en':'Current','el':'Τρέχων','es':'Actual','de':'Aktuell',
            'fr':'Actuel','it':'Attuale','pt':'Atual','ru':'Текущий'}
for _lng, _v in _DNS_CUR.items():
    CUST_LABELS.setdefault(_lng, {})['dns_current'] = _v

# ── One-line "what it does" descriptions shown on hover in the Tools tab ──
TOOL_DESC = {
 'en':{'t_diskcleanup':'Free up disk space','t_storage':'Storage usage & cleanup',
       't_optimize':'Defragment / optimize drives','t_apps':'Installed apps & uninstall',
       't_tempfolder':'Open the Temp files folder','t_cleartemp':'Delete temporary files',
       't_recyclebin':'Empty the Recycle Bin','t_ramcheck':'Test your RAM for errors',
       't_taskmgr':'Processes & performance','t_resmon':'Live CPU/RAM/disk/network use',
       't_msinfo':'Full hardware & system report','t_reliability':'Stability & crash history',
       't_dxdiag':'DirectX & GPU diagnostics','t_power':'Power plan settings',
       't_startup':'Apps that run at startup','t_visualfx':'Animations & visual effects',
       't_graphics':'Per-app GPU preference','t_dnsboost':'Find the fastest DNS server',
       't_netstatus':'Network status & properties','t_adapters':'Network adapter settings',
       't_flushdns':'Clear the DNS cache','t_update':'Check for Windows updates',
       't_security':'Antivirus & firewall','t_restore':'Restore to an earlier point',
       't_devmgr':'Manage hardware devices'},
 'el':{'t_diskcleanup':'Ελευθέρωσε χώρο στον δίσκο','t_storage':'Χρήση & καθαρισμός αποθήκευσης',
       't_optimize':'Ανασυγκρότηση / βελτιστοποίηση','t_apps':'Εγκατεστημένες εφαρμογές & απεγκατάσταση',
       't_tempfolder':'Άνοιγμα φακέλου Temp','t_cleartemp':'Διαγραφή προσωρινών αρχείων',
       't_recyclebin':'Άδειασμα Κάδου','t_ramcheck':'Έλεγχος RAM για σφάλματα',
       't_taskmgr':'Διεργασίες & επιδόσεις','t_resmon':'Ζωντανή χρήση CPU/RAM/δίσκου/δικτύου',
       't_msinfo':'Πλήρης αναφορά υλικού','t_reliability':'Σταθερότητα & ιστορικό σφαλμάτων',
       't_dxdiag':'Διαγνωστικά DirectX & GPU','t_power':'Ρυθμίσεις σχεδίου ενέργειας',
       't_startup':'Εφαρμογές που ξεκινούν με τα Windows','t_visualfx':'Κινήσεις & οπτικά εφέ',
       't_graphics':'Προτίμηση GPU ανά εφαρμογή','t_dnsboost':'Βρες τον γρηγορότερο DNS',
       't_netstatus':'Κατάσταση & ιδιότητες δικτύου','t_adapters':'Ρυθμίσεις προσαρμογέα δικτύου',
       't_flushdns':'Καθαρισμός μνήμης DNS','t_update':'Έλεγχος για ενημερώσεις Windows',
       't_security':'Antivirus & τείχος προστασίας','t_restore':'Επαναφορά σε προηγούμενο σημείο',
       't_devmgr':'Διαχείριση συσκευών υλικού'},
 'es':{'t_diskcleanup':'Liberar espacio en disco','t_storage':'Uso y limpieza de almacenamiento',
       't_optimize':'Desfragmentar / optimizar','t_apps':'Apps instaladas y desinstalar',
       't_tempfolder':'Abrir la carpeta Temp','t_cleartemp':'Eliminar archivos temporales',
       't_recyclebin':'Vaciar la papelera','t_ramcheck':'Probar la RAM en busca de errores',
       't_taskmgr':'Procesos y rendimiento','t_resmon':'Uso en vivo CPU/RAM/disco/red',
       't_msinfo':'Informe completo del sistema','t_reliability':'Estabilidad e historial de fallos',
       't_dxdiag':'Diagnóstico DirectX y GPU','t_power':'Opciones del plan de energía',
       't_startup':'Apps que inician con Windows','t_visualfx':'Animaciones y efectos visuales',
       't_graphics':'Preferencia de GPU por app','t_dnsboost':'Encuentra el DNS más rápido',
       't_netstatus':'Estado y propiedades de red','t_adapters':'Configuración del adaptador',
       't_flushdns':'Vaciar la caché DNS','t_update':'Buscar actualizaciones de Windows',
       't_security':'Antivirus y firewall','t_restore':'Restaurar a un punto anterior',
       't_devmgr':'Administrar dispositivos'},
 'de':{'t_diskcleanup':'Speicherplatz freigeben','t_storage':'Speichernutzung & Bereinigung',
       't_optimize':'Defragmentieren / optimieren','t_apps':'Installierte Apps & Deinstallation',
       't_tempfolder':'Temp-Ordner öffnen','t_cleartemp':'Temporäre Dateien löschen',
       't_recyclebin':'Papierkorb leeren','t_ramcheck':'RAM auf Fehler testen',
       't_taskmgr':'Prozesse & Leistung','t_resmon':'Live CPU/RAM/Disk/Netz-Nutzung',
       't_msinfo':'Vollständiger Systembericht','t_reliability':'Stabilität & Absturzverlauf',
       't_dxdiag':'DirectX- & GPU-Diagnose','t_power':'Energieplan-Einstellungen',
       't_startup':'Autostart-Apps','t_visualfx':'Animationen & visuelle Effekte',
       't_graphics':'GPU-Präferenz pro App','t_dnsboost':'Schnellsten DNS finden',
       't_netstatus':'Netzwerkstatus & Eigenschaften','t_adapters':'Netzwerkadapter-Einstellungen',
       't_flushdns':'DNS-Cache leeren','t_update':'Nach Windows-Updates suchen',
       't_security':'Antivirus & Firewall','t_restore':'Auf früheren Punkt zurücksetzen',
       't_devmgr':'Geräte verwalten'},
 'fr':{'t_diskcleanup':'Libérer de l’espace disque','t_storage':'Stockage & nettoyage',
       't_optimize':'Défragmenter / optimiser','t_apps':'Applications & désinstallation',
       't_tempfolder':'Ouvrir le dossier Temp','t_cleartemp':'Supprimer les fichiers temporaires',
       't_recyclebin':'Vider la corbeille','t_ramcheck':'Tester la RAM',
       't_taskmgr':'Processus & performances','t_resmon':'Usage CPU/RAM/disque/réseau en direct',
       't_msinfo':'Rapport système complet','t_reliability':'Stabilité & historique des pannes',
       't_dxdiag':'Diagnostic DirectX & GPU','t_power':'Options d’alimentation',
       't_startup':'Applications au démarrage','t_visualfx':'Animations & effets visuels',
       't_graphics':'Préférence GPU par appli','t_dnsboost':'Trouver le DNS le plus rapide',
       't_netstatus':'État & propriétés du réseau','t_adapters':'Paramètres de la carte réseau',
       't_flushdns':'Vider le cache DNS','t_update':'Rechercher des mises à jour',
       't_security':'Antivirus & pare-feu','t_restore':'Restaurer à un point antérieur',
       't_devmgr':'Gérer les périphériques'},
 'it':{'t_diskcleanup':'Libera spazio su disco','t_storage':'Uso & pulizia archiviazione',
       't_optimize':'Deframmenta / ottimizza','t_apps':'App installate & disinstalla',
       't_tempfolder':'Apri la cartella Temp','t_cleartemp':'Elimina file temporanei',
       't_recyclebin':'Svuota il cestino','t_ramcheck':'Verifica la RAM',
       't_taskmgr':'Processi & prestazioni','t_resmon':'Uso live CPU/RAM/disco/rete',
       't_msinfo':'Report completo del sistema','t_reliability':'Stabilità & cronologia errori',
       't_dxdiag':'Diagnostica DirectX & GPU','t_power':'Opzioni risparmio energia',
       't_startup':'App all’avvio','t_visualfx':'Animazioni & effetti visivi',
       't_graphics':'Preferenza GPU per app','t_dnsboost':'Trova il DNS più veloce',
       't_netstatus':'Stato & proprietà di rete','t_adapters':'Impostazioni scheda di rete',
       't_flushdns':'Svuota la cache DNS','t_update':'Cerca aggiornamenti di Windows',
       't_security':'Antivirus & firewall','t_restore':'Ripristina a un punto precedente',
       't_devmgr':'Gestisci dispositivi'},
 'pt':{'t_diskcleanup':'Libertar espaço em disco','t_storage':'Uso & limpeza de armazenamento',
       't_optimize':'Desfragmentar / otimizar','t_apps':'Apps instaladas & desinstalar',
       't_tempfolder':'Abrir a pasta Temp','t_cleartemp':'Eliminar ficheiros temporários',
       't_recyclebin':'Esvaziar a reciclagem','t_ramcheck':'Testar a RAM',
       't_taskmgr':'Processos & desempenho','t_resmon':'Uso ao vivo CPU/RAM/disco/rede',
       't_msinfo':'Relatório completo do sistema','t_reliability':'Estabilidade & histórico de falhas',
       't_dxdiag':'Diagnóstico DirectX & GPU','t_power':'Opções de energia',
       't_startup':'Apps no arranque','t_visualfx':'Animações & efeitos visuais',
       't_graphics':'Preferência de GPU por app','t_dnsboost':'Encontra o DNS mais rápido',
       't_netstatus':'Estado & propriedades de rede','t_adapters':'Definições da placa de rede',
       't_flushdns':'Limpar a cache DNS','t_update':'Procurar atualizações do Windows',
       't_security':'Antivírus & firewall','t_restore':'Restaurar a um ponto anterior',
       't_devmgr':'Gerir dispositivos'},
 'ru':{'t_diskcleanup':'Освободить место на диске','t_storage':'Хранилище и очистка',
       't_optimize':'Дефрагментация / оптимизация','t_apps':'Приложения и удаление',
       't_tempfolder':'Открыть папку Temp','t_cleartemp':'Удалить временные файлы',
       't_recyclebin':'Очистить корзину','t_ramcheck':'Проверить ОЗУ на ошибки',
       't_taskmgr':'Процессы и производительность','t_resmon':'Живое использование ресурсов',
       't_msinfo':'Полный отчёт о системе','t_reliability':'Стабильность и история сбоев',
       't_dxdiag':'Диагностика DirectX и GPU','t_power':'Параметры электропитания',
       't_startup':'Автозагрузка приложений','t_visualfx':'Анимации и визуальные эффекты',
       't_graphics':'Предпочтение GPU для приложений','t_dnsboost':'Найти самый быстрый DNS',
       't_netstatus':'Состояние и свойства сети','t_adapters':'Параметры сетевого адаптера',
       't_flushdns':'Очистить кэш DNS','t_update':'Проверить обновления Windows',
       't_security':'Антивирус и брандмауэр','t_restore':'Восстановить к точке',
       't_devmgr':'Управление устройствами'},
}
for _lng, _d in TOOL_DESC.items():
    CUST_LABELS.setdefault(_lng, {}).update({'desc__' + k: v for k, v in _d.items()})

# ── New tools batch (port checker, DNS apply, SHA-256, QR, password) ────
for _lng, _d in {
 'en': {'t_port':'Port checker','desc__t_port':'Which app is using a port',
        't_dnsapply':'Apply DNS','desc__t_dnsapply':'Set the fastest DNS with one click',
        't_hash':'SHA-256 file check','desc__t_hash':'Verify a download is genuine',
        't_qr':'QR generator','desc__t_qr':'Link or text to a QR code',
        't_password':'Password generator','desc__t_password':'Strong passwords, made locally',
        'port_sub':'For when a port is "taken" and you don\'t know by what.',
        'port_check':'Check','port_free':'Port {p} is free — nothing is using it.',
        'port_invalid':'Enter a port number between 1 and 65535.',
        'port_kill':'Close app','port_protected':'Protected system process',
        'port_confirm_title':'Close {name}?',
        'port_confirm':'{name} (PID {pid}) will be closed. Unsaved work in it may be lost.',
        'port_killed':'{name} closed — port {p} is free.',
        'port_kill_fail':'Could not close {name}. It may need admin rights.',
        'dns_apply':'Apply','dns_revert':'Back to automatic (router)',
        'dns_applied':'DNS set to {ip}.','dns_reverted':'DNS is automatic again (from the router).',
        'dns_apply_fail':'DNS was not changed (admin approval declined or it failed).',
        'dns_confirm_title':'Set DNS to {ip}?',
        'dns_confirm':'Windows will ask for admin approval. You can switch back to automatic any time.',
        'dns_revert_title':'Back to automatic DNS?',
        'dns_revert_body':'Windows will ask for admin approval and use the router\'s DNS again.',
        'dns_msix':'Applying DNS is not available in the Microsoft Store version — use the network settings below.',
        'hash_sub':'Pick a file: its SHA-256 is calculated locally and compared with the expected one.',
        'hash_choose':'Choose file…','hash_compare':'Compare','hash_computing':'Calculating…',
        'hash_match':'✓ Match — the file is genuine and intact.',
        'hash_mismatch':'✗ No match — do not trust this file.',
        'hash_expected':'Paste the expected hash','hash_copy':'Copy hash','hash_copied':'Hash copied',
        'qr_sub':'Link or text → QR code to copy or save as PNG. Made locally.',
        'qr_create':'Create','qr_copy':'Copy image','qr_save':'Save PNG','qr_saved':'QR saved',
        'qr_copied':'QR image copied','qr_placeholder':'https://example.com or any text',
        'pw_sub':'A strong password, made locally — it never leaves this PC.',
        'pw_new':'New password','pw_copy':'Copy','pw_copied':'Copied — clipboard clears in 30 s',
        'pw_length':'Length','pw_symbols':'Symbols (!@#$…)',
        'pw_medium':'Fair — use 16+ characters','pw_strong':'Strong','pw_very':'Very strong'},
 'el': {'t_port':'Έλεγχος port','desc__t_port':'Ποια εφαρμογή χρησιμοποιεί ένα port',
        't_dnsapply':'Εφαρμογή DNS','desc__t_dnsapply':'Ο γρηγορότερος DNS με ένα κλικ',
        't_hash':'Έλεγχος αρχείου SHA-256','desc__t_hash':'Έλεγξε ότι ένα download είναι αυθεντικό',
        't_qr':'QR generator','desc__t_qr':'Link ή κείμενο σε QR code',
        't_password':'Password generator','desc__t_password':'Ισχυροί κωδικοί, τοπικά',
        'port_sub':'Για όταν ένα port είναι «πιασμένο» και δεν ξέρεις από τι.',
        'port_check':'Έλεγχος','port_free':'Το port {p} είναι ελεύθερο — δεν το χρησιμοποιεί τίποτα.',
        'port_invalid':'Βάλε αριθμό port από 1 έως 65535.',
        'port_kill':'Κλείσιμο','port_protected':'Προστατευμένη διεργασία συστήματος',
        'port_confirm_title':'Κλείσιμο του {name};',
        'port_confirm':'Το {name} (PID {pid}) θα κλείσει. Τυχόν μη αποθηκευμένη δουλειά μπορεί να χαθεί.',
        'port_killed':'Το {name} έκλεισε — το port {p} είναι ελεύθερο.',
        'port_kill_fail':'Δεν έκλεισε το {name}. Ίσως χρειάζεται δικαιώματα διαχειριστή.',
        'dns_apply':'Εφαρμογή','dns_revert':'Επαναφορά σε αυτόματο (router)',
        'dns_applied':'Ο DNS άλλαξε σε {ip}.','dns_reverted':'Ο DNS είναι ξανά αυτόματος (από το router).',
        'dns_apply_fail':'Ο DNS δεν άλλαξε (απορρίφθηκε η έγκριση διαχειριστή ή απέτυχε).',
        'dns_confirm_title':'Αλλαγή DNS σε {ip};',
        'dns_confirm':'Τα Windows θα ζητήσουν έγκριση διαχειριστή. Μπορείς να γυρίσεις σε αυτόματο όποτε θες.',
        'dns_revert_title':'Επαναφορά σε αυτόματο DNS;',
        'dns_revert_body':'Τα Windows θα ζητήσουν έγκριση διαχειριστή και θα χρησιμοποιούν ξανά τον DNS του router.',
        'dns_msix':'Η εφαρμογή DNS δεν είναι διαθέσιμη στην έκδοση Microsoft Store — χρησιμοποίησε τις ρυθμίσεις δικτύου παρακάτω.',
        'hash_sub':'Διάλεξε αρχείο: το SHA-256 υπολογίζεται τοπικά και συγκρίνεται με το αναμενόμενο.',
        'hash_choose':'Επιλογή αρχείου…','hash_compare':'Σύγκριση','hash_computing':'Υπολογισμός…',
        'hash_match':'✓ Ταιριάζει — το αρχείο είναι αυθεντικό και ακέραιο.',
        'hash_mismatch':'✗ Δεν ταιριάζει — μην εμπιστευτείς αυτό το αρχείο.',
        'hash_expected':'Επικόλλησε το αναμενόμενο hash','hash_copy':'Αντιγραφή hash','hash_copied':'Το hash αντιγράφηκε',
        'qr_sub':'Link ή κείμενο → QR για αντιγραφή ή αποθήκευση PNG. Τοπικά.',
        'qr_create':'Δημιουργία','qr_copy':'Αντιγραφή εικόνας','qr_save':'Αποθήκευση PNG','qr_saved':'Το QR αποθηκεύτηκε',
        'qr_copied':'Η εικόνα QR αντιγράφηκε','qr_placeholder':'https://example.com ή οποιοδήποτε κείμενο',
        'pw_sub':'Ισχυρός κωδικός, τοπικά — δεν φεύγει από αυτό το PC.',
        'pw_new':'Νέος κωδικός','pw_copy':'Αντιγραφή','pw_copied':'Αντιγράφηκε — το πρόχειρο καθαρίζει σε 30 δευτ.',
        'pw_length':'Μήκος','pw_symbols':'Σύμβολα (!@#$…)',
        'pw_medium':'Μέτριος — βάλε 16+ χαρακτήρες','pw_strong':'Ισχυρός','pw_very':'Πολύ ισχυρός'},
 'es': {'t_port':'Comprobar puerto','desc__t_port':'Qué app usa un puerto',
        't_dnsapply':'Aplicar DNS','desc__t_dnsapply':'El DNS más rápido con un clic',
        't_hash':'Comprobar SHA-256','desc__t_hash':'Verifica que una descarga es genuina',
        't_qr':'Generador QR','desc__t_qr':'Enlace o texto a código QR',
        't_password':'Generador de contraseñas','desc__t_password':'Contraseñas fuertes, locales',
        'port_sub':'Para cuando un puerto está «ocupado» y no sabes por qué.',
        'port_check':'Comprobar','port_free':'El puerto {p} está libre.',
        'port_invalid':'Introduce un puerto entre 1 y 65535.',
        'port_kill':'Cerrar app','port_protected':'Proceso protegido del sistema',
        'port_confirm_title':'¿Cerrar {name}?',
        'port_confirm':'{name} (PID {pid}) se cerrará. El trabajo sin guardar puede perderse.',
        'port_killed':'{name} cerrado — puerto {p} libre.',
        'port_kill_fail':'No se pudo cerrar {name}. Puede necesitar admin.',
        'dns_apply':'Aplicar','dns_revert':'Volver a automático (router)',
        'dns_applied':'DNS cambiado a {ip}.','dns_reverted':'DNS automático de nuevo (router).',
        'dns_apply_fail':'El DNS no cambió (aprobación rechazada o falló).',
        'dns_confirm_title':'¿Cambiar DNS a {ip}?',
        'dns_confirm':'Windows pedirá aprobación de administrador. Puedes volver a automático cuando quieras.',
        'dns_revert_title':'¿Volver a DNS automático?',
        'dns_revert_body':'Windows pedirá aprobación y usará el DNS del router.',
        'dns_msix':'Aplicar DNS no está disponible en la versión de Microsoft Store.',
        'hash_sub':'Elige un archivo: su SHA-256 se calcula localmente y se compara.',
        'hash_choose':'Elegir archivo…','hash_compare':'Comparar','hash_computing':'Calculando…',
        'hash_match':'✓ Coincide — el archivo es genuino.',
        'hash_mismatch':'✗ No coincide — no confíes en este archivo.',
        'hash_expected':'Pega el hash esperado','hash_copy':'Copiar hash','hash_copied':'Hash copiado',
        'qr_sub':'Enlace o texto → QR para copiar o guardar PNG. Local.',
        'qr_create':'Crear','qr_copy':'Copiar imagen','qr_save':'Guardar PNG','qr_saved':'QR guardado',
        'qr_copied':'Imagen QR copiada','qr_placeholder':'https://ejemplo.com o cualquier texto',
        'pw_sub':'Contraseña fuerte, local — nunca sale de este PC.',
        'pw_new':'Nueva contraseña','pw_copy':'Copiar','pw_copied':'Copiada — el portapapeles se limpia en 30 s',
        'pw_length':'Longitud','pw_symbols':'Símbolos (!@#$…)',
        'pw_medium':'Regular — usa 16+ caracteres','pw_strong':'Fuerte','pw_very':'Muy fuerte'},
 'de': {'t_port':'Port prüfen','desc__t_port':'Welche App einen Port nutzt',
        't_dnsapply':'DNS anwenden','desc__t_dnsapply':'Schnellster DNS mit einem Klick',
        't_hash':'SHA-256-Dateiprüfung','desc__t_hash':'Prüfen, ob ein Download echt ist',
        't_qr':'QR-Generator','desc__t_qr':'Link oder Text als QR-Code',
        't_password':'Passwort-Generator','desc__t_password':'Starke Passwörter, lokal',
        'port_sub':'Wenn ein Port „belegt“ ist und du nicht weißt, wovon.',
        'port_check':'Prüfen','port_free':'Port {p} ist frei.',
        'port_invalid':'Portnummer zwischen 1 und 65535 eingeben.',
        'port_kill':'App schließen','port_protected':'Geschützter Systemprozess',
        'port_confirm_title':'{name} schließen?',
        'port_confirm':'{name} (PID {pid}) wird geschlossen. Ungespeicherte Arbeit kann verloren gehen.',
        'port_killed':'{name} geschlossen — Port {p} ist frei.',
        'port_kill_fail':'{name} konnte nicht geschlossen werden. Evtl. Admin nötig.',
        'dns_apply':'Anwenden','dns_revert':'Zurück zu automatisch (Router)',
        'dns_applied':'DNS auf {ip} gesetzt.','dns_reverted':'DNS wieder automatisch (Router).',
        'dns_apply_fail':'DNS nicht geändert (Admin abgelehnt oder fehlgeschlagen).',
        'dns_confirm_title':'DNS auf {ip} setzen?',
        'dns_confirm':'Windows fragt nach Admin-Freigabe. Automatisch geht jederzeit wieder.',
        'dns_revert_title':'Zurück zu automatischem DNS?',
        'dns_revert_body':'Windows fragt nach Admin-Freigabe und nutzt wieder den Router-DNS.',
        'dns_msix':'DNS anwenden ist in der Microsoft-Store-Version nicht verfügbar.',
        'hash_sub':'Datei wählen: SHA-256 wird lokal berechnet und verglichen.',
        'hash_choose':'Datei wählen…','hash_compare':'Vergleichen','hash_computing':'Berechne…',
        'hash_match':'✓ Stimmt überein — die Datei ist echt.',
        'hash_mismatch':'✗ Keine Übereinstimmung — dieser Datei nicht trauen.',
        'hash_expected':'Erwarteten Hash einfügen','hash_copy':'Hash kopieren','hash_copied':'Hash kopiert',
        'qr_sub':'Link oder Text → QR zum Kopieren oder als PNG. Lokal.',
        'qr_create':'Erstellen','qr_copy':'Bild kopieren','qr_save':'PNG speichern','qr_saved':'QR gespeichert',
        'qr_copied':'QR-Bild kopiert','qr_placeholder':'https://example.com oder beliebiger Text',
        'pw_sub':'Starkes Passwort, lokal — verlässt diesen PC nie.',
        'pw_new':'Neues Passwort','pw_copy':'Kopieren','pw_copied':'Kopiert — Zwischenablage wird in 30 s geleert',
        'pw_length':'Länge','pw_symbols':'Symbole (!@#$…)',
        'pw_medium':'Mittel — 16+ Zeichen nutzen','pw_strong':'Stark','pw_very':'Sehr stark'},
 'fr': {'t_port':'Vérifier un port','desc__t_port':'Quelle appli utilise un port',
        't_dnsapply':'Appliquer le DNS','desc__t_dnsapply':'Le DNS le plus rapide en un clic',
        't_hash':'Vérification SHA-256','desc__t_hash':'Vérifier qu’un téléchargement est authentique',
        't_qr':'Générateur QR','desc__t_qr':'Lien ou texte en code QR',
        't_password':'Générateur de mot de passe','desc__t_password':'Mots de passe forts, en local',
        'port_sub':'Quand un port est « pris » sans savoir par quoi.',
        'port_check':'Vérifier','port_free':'Le port {p} est libre.',
        'port_invalid':'Entrez un port entre 1 et 65535.',
        'port_kill':'Fermer l’appli','port_protected':'Processus système protégé',
        'port_confirm_title':'Fermer {name} ?',
        'port_confirm':'{name} (PID {pid}) va se fermer. Le travail non enregistré peut être perdu.',
        'port_killed':'{name} fermé — port {p} libre.',
        'port_kill_fail':'Impossible de fermer {name}. Admin peut-être requis.',
        'dns_apply':'Appliquer','dns_revert':'Retour à automatique (box)',
        'dns_applied':'DNS défini sur {ip}.','dns_reverted':'DNS automatique à nouveau (box).',
        'dns_apply_fail':'DNS inchangé (approbation refusée ou échec).',
        'dns_confirm_title':'Définir le DNS sur {ip} ?',
        'dns_confirm':'Windows demandera une approbation admin. Retour à automatique à tout moment.',
        'dns_revert_title':'Retour au DNS automatique ?',
        'dns_revert_body':'Windows demandera une approbation et réutilisera le DNS de la box.',
        'dns_msix':'L’application du DNS n’est pas disponible dans la version Microsoft Store.',
        'hash_sub':'Choisissez un fichier : son SHA-256 est calculé localement et comparé.',
        'hash_choose':'Choisir un fichier…','hash_compare':'Comparer','hash_computing':'Calcul…',
        'hash_match':'✓ Correspond — le fichier est authentique.',
        'hash_mismatch':'✗ Ne correspond pas — ne faites pas confiance à ce fichier.',
        'hash_expected':'Collez le hash attendu','hash_copy':'Copier le hash','hash_copied':'Hash copié',
        'qr_sub':'Lien ou texte → QR à copier ou enregistrer en PNG. Local.',
        'qr_create':'Créer','qr_copy':'Copier l’image','qr_save':'Enregistrer PNG','qr_saved':'QR enregistré',
        'qr_copied':'Image QR copiée','qr_placeholder':'https://example.com ou tout texte',
        'pw_sub':'Mot de passe fort, en local — il ne quitte jamais ce PC.',
        'pw_new':'Nouveau mot de passe','pw_copy':'Copier','pw_copied':'Copié — presse-papiers effacé dans 30 s',
        'pw_length':'Longueur','pw_symbols':'Symboles (!@#$…)',
        'pw_medium':'Moyen — utilisez 16+ caractères','pw_strong':'Fort','pw_very':'Très fort'},
 'it': {'t_port':'Controlla porta','desc__t_port':'Quale app usa una porta',
        't_dnsapply':'Applica DNS','desc__t_dnsapply':'Il DNS più veloce con un clic',
        't_hash':'Verifica SHA-256','desc__t_hash':'Verifica che un download sia genuino',
        't_qr':'Generatore QR','desc__t_qr':'Link o testo in codice QR',
        't_password':'Generatore password','desc__t_password':'Password forti, in locale',
        'port_sub':'Quando una porta è «occupata» e non sai da cosa.',
        'port_check':'Controlla','port_free':'La porta {p} è libera.',
        'port_invalid':'Inserisci una porta tra 1 e 65535.',
        'port_kill':'Chiudi app','port_protected':'Processo di sistema protetto',
        'port_confirm_title':'Chiudere {name}?',
        'port_confirm':'{name} (PID {pid}) verrà chiuso. Il lavoro non salvato può andare perso.',
        'port_killed':'{name} chiuso — porta {p} libera.',
        'port_kill_fail':'Impossibile chiudere {name}. Potrebbe servire admin.',
        'dns_apply':'Applica','dns_revert':'Torna ad automatico (router)',
        'dns_applied':'DNS impostato su {ip}.','dns_reverted':'DNS di nuovo automatico (router).',
        'dns_apply_fail':'DNS non cambiato (approvazione rifiutata o errore).',
        'dns_confirm_title':'Impostare DNS su {ip}?',
        'dns_confirm':'Windows chiederà l’approvazione admin. Puoi tornare ad automatico quando vuoi.',
        'dns_revert_title':'Tornare a DNS automatico?',
        'dns_revert_body':'Windows chiederà l’approvazione e userà il DNS del router.',
        'dns_msix':'Applicare il DNS non è disponibile nella versione Microsoft Store.',
        'hash_sub':'Scegli un file: lo SHA-256 è calcolato in locale e confrontato.',
        'hash_choose':'Scegli file…','hash_compare':'Confronta','hash_computing':'Calcolo…',
        'hash_match':'✓ Corrisponde — il file è genuino.',
        'hash_mismatch':'✗ Non corrisponde — non fidarti di questo file.',
        'hash_expected':'Incolla l’hash atteso','hash_copy':'Copia hash','hash_copied':'Hash copiato',
        'qr_sub':'Link o testo → QR da copiare o salvare PNG. Locale.',
        'qr_create':'Crea','qr_copy':'Copia immagine','qr_save':'Salva PNG','qr_saved':'QR salvato',
        'qr_copied':'Immagine QR copiata','qr_placeholder':'https://example.com o qualsiasi testo',
        'pw_sub':'Password forte, in locale — non lascia mai questo PC.',
        'pw_new':'Nuova password','pw_copy':'Copia','pw_copied':'Copiata — appunti puliti tra 30 s',
        'pw_length':'Lunghezza','pw_symbols':'Simboli (!@#$…)',
        'pw_medium':'Media — usa 16+ caratteri','pw_strong':'Forte','pw_very':'Molto forte'},
 'pt': {'t_port':'Verificar porta','desc__t_port':'Que app usa uma porta',
        't_dnsapply':'Aplicar DNS','desc__t_dnsapply':'O DNS mais rápido com um clique',
        't_hash':'Verificação SHA-256','desc__t_hash':'Verifica se um download é genuíno',
        't_qr':'Gerador QR','desc__t_qr':'Link ou texto em código QR',
        't_password':'Gerador de passwords','desc__t_password':'Passwords fortes, localmente',
        'port_sub':'Quando uma porta está «ocupada» e não sabes porquê.',
        'port_check':'Verificar','port_free':'A porta {p} está livre.',
        'port_invalid':'Introduz uma porta entre 1 e 65535.',
        'port_kill':'Fechar app','port_protected':'Processo de sistema protegido',
        'port_confirm_title':'Fechar {name}?',
        'port_confirm':'{name} (PID {pid}) será fechado. Trabalho não guardado pode perder-se.',
        'port_killed':'{name} fechado — porta {p} livre.',
        'port_kill_fail':'Não foi possível fechar {name}. Pode precisar de admin.',
        'dns_apply':'Aplicar','dns_revert':'Voltar a automático (router)',
        'dns_applied':'DNS definido para {ip}.','dns_reverted':'DNS automático outra vez (router).',
        'dns_apply_fail':'DNS não alterado (aprovação recusada ou falhou).',
        'dns_confirm_title':'Definir DNS para {ip}?',
        'dns_confirm':'O Windows pedirá aprovação de administrador. Podes voltar a automático quando quiseres.',
        'dns_revert_title':'Voltar a DNS automático?',
        'dns_revert_body':'O Windows pedirá aprovação e usará o DNS do router.',
        'dns_msix':'Aplicar DNS não está disponível na versão Microsoft Store.',
        'hash_sub':'Escolhe um ficheiro: o SHA-256 é calculado localmente e comparado.',
        'hash_choose':'Escolher ficheiro…','hash_compare':'Comparar','hash_computing':'A calcular…',
        'hash_match':'✓ Corresponde — o ficheiro é genuíno.',
        'hash_mismatch':'✗ Não corresponde — não confies neste ficheiro.',
        'hash_expected':'Cola o hash esperado','hash_copy':'Copiar hash','hash_copied':'Hash copiado',
        'qr_sub':'Link ou texto → QR para copiar ou guardar PNG. Local.',
        'qr_create':'Criar','qr_copy':'Copiar imagem','qr_save':'Guardar PNG','qr_saved':'QR guardado',
        'qr_copied':'Imagem QR copiada','qr_placeholder':'https://example.com ou qualquer texto',
        'pw_sub':'Password forte, localmente — nunca sai deste PC.',
        'pw_new':'Nova password','pw_copy':'Copiar','pw_copied':'Copiada — área de transferência limpa em 30 s',
        'pw_length':'Comprimento','pw_symbols':'Símbolos (!@#$…)',
        'pw_medium':'Média — usa 16+ caracteres','pw_strong':'Forte','pw_very':'Muito forte'},
 'ru': {'t_port':'Проверка порта','desc__t_port':'Какое приложение использует порт',
        't_dnsapply':'Применить DNS','desc__t_dnsapply':'Самый быстрый DNS в один клик',
        't_hash':'Проверка SHA-256','desc__t_hash':'Проверить подлинность загрузки',
        't_qr':'Генератор QR','desc__t_qr':'Ссылка или текст в QR-код',
        't_password':'Генератор паролей','desc__t_password':'Надёжные пароли, локально',
        'port_sub':'Когда порт «занят» и непонятно чем.',
        'port_check':'Проверить','port_free':'Порт {p} свободен.',
        'port_invalid':'Введите порт от 1 до 65535.',
        'port_kill':'Закрыть приложение','port_protected':'Защищённый системный процесс',
        'port_confirm_title':'Закрыть {name}?',
        'port_confirm':'{name} (PID {pid}) будет закрыто. Несохранённая работа может пропасть.',
        'port_killed':'{name} закрыто — порт {p} свободен.',
        'port_kill_fail':'Не удалось закрыть {name}. Возможно, нужен админ.',
        'dns_apply':'Применить','dns_revert':'Назад к автоматическому (роутер)',
        'dns_applied':'DNS изменён на {ip}.','dns_reverted':'DNS снова автоматический (роутер).',
        'dns_apply_fail':'DNS не изменён (отклонено или ошибка).',
        'dns_confirm_title':'Изменить DNS на {ip}?',
        'dns_confirm':'Windows запросит подтверждение администратора. Вернуться к автоматическому можно в любой момент.',
        'dns_revert_title':'Вернуться к автоматическому DNS?',
        'dns_revert_body':'Windows запросит подтверждение и снова будет использовать DNS роутера.',
        'dns_msix':'Применение DNS недоступно в версии из Microsoft Store.',
        'hash_sub':'Выберите файл: SHA-256 считается локально и сравнивается.',
        'hash_choose':'Выбрать файл…','hash_compare':'Сравнить','hash_computing':'Вычисление…',
        'hash_match':'✓ Совпадает — файл подлинный.',
        'hash_mismatch':'✗ Не совпадает — не доверяйте этому файлу.',
        'hash_expected':'Вставьте ожидаемый хэш','hash_copy':'Копировать хэш','hash_copied':'Хэш скопирован',
        'qr_sub':'Ссылка или текст → QR для копирования или PNG. Локально.',
        'qr_create':'Создать','qr_copy':'Копировать картинку','qr_save':'Сохранить PNG','qr_saved':'QR сохранён',
        'qr_copied':'Картинка QR скопирована','qr_placeholder':'https://example.com или любой текст',
        'pw_sub':'Надёжный пароль, локально — не покидает этот ПК.',
        'pw_new':'Новый пароль','pw_copy':'Копировать','pw_copied':'Скопировано — буфер очистится через 30 с',
        'pw_length':'Длина','pw_symbols':'Символы (!@#$…)',
        'pw_medium':'Средний — используйте 16+ символов','pw_strong':'Надёжный','pw_very':'Очень надёжный'},
}.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── New tools batch 2 (image converter, Pomodoro, restore & system check) ──
for _lng, _d in {
 'en': {'t_imgconv':'Image converter','desc__t_imgconv':'Convert & shrink many images at once',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Focus timer, visible on the bar',
        't_syscheck':'Restore & system check','desc__t_syscheck':'Restore point + SFC/DISM repair scan',
        'img_sub':'Many images at once — format, max width and quality. Originals are never touched; results go to a "converted" folder next to them.',
        'img_choose':'Choose images…','img_none':'No images chosen yet',
        'img_selected':'{n} images · {size} total','img_width':'Max width','img_quality':'Quality',
        'img_convert':'Convert','img_converting':'Converting {i}/{n}…',
        'img_done':'✓ Done — {n} images, {before} → {after} ({pct}%)',
        'img_failed':'{n} could not be converted (skipped).',
        'pomo_sub':'Focus, then a break — the time also shows on the PulseDeck bar. Click the bar cell to come back here.',
        'pomo_focus':'Focus','pomo_break':'Break','pomo_start':'Start','pomo_pause':'Pause',
        'pomo_resume':'Resume','pomo_reset':'Reset','pomo_ready':'Ready to focus',
        'pomo_focusing':'Focusing…','pomo_breaking':'Break time','pomo_paused':'Paused',
        'pomo_done_focus':'Focus done — break time!','pomo_done_break':'Break over — ready for another round?',
        'sys_sub':'For when "something broke" — always with confirmation and an admin prompt, never silently.',
        'sys_rp':'Restore point','sys_rp_desc':'Create a restore point before changes or installs',
        'sys_rp_btn':'Create','sys_rp_title':'Create a restore point?',
        'sys_rp_confirm':'Windows will ask for admin approval. Nothing else changes.',
        'sys_rp_done':'✓ Restore point created.',
        'sys_rp_fail':'Could not create it — System Protection may be off, or Windows allows only one restore point per day.',
        'sys_check':'System file check','sys_check_desc':'SFC + DISM — finds and repairs damaged Windows files (takes a while)',
        'sys_check_btn':'Check','sys_check_title':'Run the system check?',
        'sys_check_confirm':'Windows will ask for admin approval. SFC and DISM can take 10–30 minutes; you can close this panel meanwhile.',
        'sys_check_sfc':'Running SFC — verifying system files…',
        'sys_check_dism':'Running DISM — checking the Windows image…',
        'sys_check_ok':'✓ Check complete — no unrepaired problems reported.',
        'sys_check_restart':'✓ Repairs done — restart Windows to finish.',
        'sys_check_fail':'The check reported problems it could not repair, or admin approval was declined.',
        'sys_msix':'Not available in the Microsoft Store version — the sandbox blocks admin tools.'},
 'el': {'t_imgconv':'Μετατροπέας εικόνων','desc__t_imgconv':'Μετατροπή & σμίκρυνση πολλών εικόνων μαζί',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Χρονόμετρο εστίασης, ορατό στη μπάρα',
        't_syscheck':'Επαναφορά & έλεγχος συστήματος','desc__t_syscheck':'Σημείο επαναφοράς + έλεγχος SFC/DISM',
        'img_sub':'Πολλές εικόνες μαζί — μορφή, μέγιστο πλάτος και ποιότητα. Τα πρωτότυπα δεν πειράζονται· τα αποτελέσματα πάνε σε φάκελο «converted» δίπλα τους.',
        'img_choose':'Επιλογή εικόνων…','img_none':'Δεν επιλέχθηκαν εικόνες ακόμη',
        'img_selected':'{n} εικόνες · σύνολο {size}','img_width':'Μέγιστο πλάτος','img_quality':'Ποιότητα',
        'img_convert':'Μετατροπή','img_converting':'Μετατροπή {i}/{n}…',
        'img_done':'✓ Έτοιμο — {n} εικόνες, {before} → {after} ({pct}%)',
        'img_failed':'{n} δεν μετατράπηκαν (παραλείφθηκαν).',
        'pomo_sub':'Εστίαση και μετά διάλειμμα — ο χρόνος φαίνεται και στη μπάρα του PulseDeck. Κλικ στο κελί της μπάρας για επιστροφή εδώ.',
        'pomo_focus':'Εστίαση','pomo_break':'Διάλειμμα','pomo_start':'Ξεκίνα','pomo_pause':'Παύση',
        'pomo_resume':'Συνέχεια','pomo_reset':'Μηδενισμός','pomo_ready':'Έτοιμο για εστίαση',
        'pomo_focusing':'Εστίαση…','pomo_breaking':'Ώρα για διάλειμμα','pomo_paused':'Σε παύση',
        'pomo_done_focus':'Τέλος εστίασης — διάλειμμα!','pomo_done_break':'Τέλος διαλείμματος — άλλος γύρος;',
        'sys_sub':'Για όταν «κάτι χάλασε» — πάντα με επιβεβαίωση και έγκριση διαχειριστή, τίποτα σιωπηλά.',
        'sys_rp':'Σημείο επαναφοράς','sys_rp_desc':'Δημιουργεί restore point πριν από αλλαγές/εγκαταστάσεις',
        'sys_rp_btn':'Δημιουργία','sys_rp_title':'Δημιουργία σημείου επαναφοράς;',
        'sys_rp_confirm':'Τα Windows θα ζητήσουν έγκριση διαχειριστή. Τίποτα άλλο δεν αλλάζει.',
        'sys_rp_done':'✓ Το σημείο επαναφοράς δημιουργήθηκε.',
        'sys_rp_fail':'Δεν δημιουργήθηκε — ίσως η Προστασία Συστήματος είναι κλειστή ή τα Windows επιτρέπουν ένα σημείο επαναφοράς τη μέρα.',
        'sys_check':'Έλεγχος αρχείων συστήματος','sys_check_desc':'SFC + DISM — βρίσκει και επιδιορθώνει κατεστραμμένα αρχεία Windows (κρατάει ώρα)',
        'sys_check_btn':'Έλεγχος','sys_check_title':'Έναρξη ελέγχου συστήματος;',
        'sys_check_confirm':'Τα Windows θα ζητήσουν έγκριση διαχειριστή. SFC και DISM μπορεί να κρατήσουν 10–30 λεπτά· μπορείς να κλείσεις το panel εν τω μεταξύ.',
        'sys_check_sfc':'SFC σε εξέλιξη — επαλήθευση αρχείων συστήματος…',
        'sys_check_dism':'DISM σε εξέλιξη — έλεγχος εικόνας Windows…',
        'sys_check_ok':'✓ Έλεγχος ολοκληρώθηκε — δεν αναφέρθηκαν προβλήματα που δεν επιδιορθώθηκαν.',
        'sys_check_restart':'✓ Οι επιδιορθώσεις έγιναν — επανεκκίνηση των Windows για ολοκλήρωση.',
        'sys_check_fail':'Ο έλεγχος ανέφερε προβλήματα που δεν επιδιορθώθηκαν ή απορρίφθηκε η έγκριση διαχειριστή.',
        'sys_msix':'Δεν είναι διαθέσιμο στην έκδοση Microsoft Store — το sandbox μπλοκάρει εργαλεία διαχειριστή.'},
 'es': {'t_imgconv':'Conversor de imágenes','desc__t_imgconv':'Convierte y reduce muchas imágenes a la vez',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Temporizador de enfoque, visible en la barra',
        't_syscheck':'Restaurar y comprobar sistema','desc__t_syscheck':'Punto de restauración + escaneo SFC/DISM',
        'img_sub':'Muchas imágenes a la vez — formato, ancho máximo y calidad. Los originales no se tocan; los resultados van a una carpeta «converted».',
        'img_choose':'Elegir imágenes…','img_none':'Aún no hay imágenes',
        'img_selected':'{n} imágenes · {size} en total','img_width':'Ancho máximo','img_quality':'Calidad',
        'img_convert':'Convertir','img_converting':'Convirtiendo {i}/{n}…',
        'img_done':'✓ Listo — {n} imágenes, {before} → {after} ({pct}%)',
        'img_failed':'{n} no se pudieron convertir (omitidas).',
        'pomo_sub':'Enfoque y luego descanso — el tiempo también se ve en la barra. Haz clic en la celda para volver aquí.',
        'pomo_focus':'Enfoque','pomo_break':'Descanso','pomo_start':'Iniciar','pomo_pause':'Pausa',
        'pomo_resume':'Seguir','pomo_reset':'Reiniciar','pomo_ready':'Listo para enfocarse',
        'pomo_focusing':'Enfocando…','pomo_breaking':'Hora de descansar','pomo_paused':'En pausa',
        'pomo_done_focus':'Enfoque terminado — ¡descanso!','pomo_done_break':'Descanso terminado — ¿otra ronda?',
        'sys_sub':'Para cuando «algo se rompió» — siempre con confirmación y aprobación de administrador.',
        'sys_rp':'Punto de restauración','sys_rp_desc':'Crea un punto de restauración antes de cambios o instalaciones',
        'sys_rp_btn':'Crear','sys_rp_title':'¿Crear un punto de restauración?',
        'sys_rp_confirm':'Windows pedirá aprobación de administrador. Nada más cambia.',
        'sys_rp_done':'✓ Punto de restauración creado.',
        'sys_rp_fail':'No se pudo crear — la Protección del sistema puede estar desactivada, o Windows permite solo uno al día.',
        'sys_check':'Comprobación de archivos','sys_check_desc':'SFC + DISM — encuentra y repara archivos de Windows dañados (tarda)',
        'sys_check_btn':'Comprobar','sys_check_title':'¿Ejecutar la comprobación?',
        'sys_check_confirm':'Windows pedirá aprobación de administrador. SFC y DISM pueden tardar 10–30 minutos; puedes cerrar este panel.',
        'sys_check_sfc':'SFC en curso — verificando archivos del sistema…',
        'sys_check_dism':'DISM en curso — comprobando la imagen de Windows…',
        'sys_check_ok':'✓ Comprobación completa — sin problemas sin reparar.',
        'sys_check_restart':'✓ Reparaciones hechas — reinicia Windows para terminar.',
        'sys_check_fail':'La comprobación informó de problemas sin reparar, o se rechazó la aprobación.',
        'sys_msix':'No disponible en la versión de Microsoft Store.'},
 'de': {'t_imgconv':'Bildkonverter','desc__t_imgconv':'Viele Bilder auf einmal umwandeln & verkleinern',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Fokus-Timer, sichtbar in der Leiste',
        't_syscheck':'Wiederherstellung & Systemprüfung','desc__t_syscheck':'Wiederherstellungspunkt + SFC/DISM-Scan',
        'img_sub':'Viele Bilder auf einmal — Format, Maximalbreite und Qualität. Originale bleiben unberührt; Ergebnisse kommen in einen „converted“-Ordner daneben.',
        'img_choose':'Bilder wählen…','img_none':'Noch keine Bilder gewählt',
        'img_selected':'{n} Bilder · {size} gesamt','img_width':'Maximalbreite','img_quality':'Qualität',
        'img_convert':'Umwandeln','img_converting':'Wandle um {i}/{n}…',
        'img_done':'✓ Fertig — {n} Bilder, {before} → {after} ({pct}%)',
        'img_failed':'{n} konnten nicht umgewandelt werden (übersprungen).',
        'pomo_sub':'Fokus, dann Pause — die Zeit steht auch in der PulseDeck-Leiste. Klick auf die Zelle führt hierher zurück.',
        'pomo_focus':'Fokus','pomo_break':'Pause','pomo_start':'Start','pomo_pause':'Pause',
        'pomo_resume':'Weiter','pomo_reset':'Zurücksetzen','pomo_ready':'Bereit für Fokus',
        'pomo_focusing':'Fokussieren…','pomo_breaking':'Pausenzeit','pomo_paused':'Pausiert',
        'pomo_done_focus':'Fokus fertig — Pause!','pomo_done_break':'Pause vorbei — noch eine Runde?',
        'sys_sub':'Wenn „etwas kaputtging“ — immer mit Bestätigung und Admin-Freigabe, nie still.',
        'sys_rp':'Wiederherstellungspunkt','sys_rp_desc':'Erstellt einen Punkt vor Änderungen oder Installationen',
        'sys_rp_btn':'Erstellen','sys_rp_title':'Wiederherstellungspunkt erstellen?',
        'sys_rp_confirm':'Windows fragt nach Admin-Freigabe. Sonst ändert sich nichts.',
        'sys_rp_done':'✓ Wiederherstellungspunkt erstellt.',
        'sys_rp_fail':'Konnte nicht erstellt werden — Systemschutz evtl. aus, oder Windows erlaubt nur einen pro Tag.',
        'sys_check':'Systemdateiprüfung','sys_check_desc':'SFC + DISM — findet und repariert beschädigte Windows-Dateien (dauert)',
        'sys_check_btn':'Prüfen','sys_check_title':'Systemprüfung starten?',
        'sys_check_confirm':'Windows fragt nach Admin-Freigabe. SFC und DISM können 10–30 Minuten dauern; das Panel kann geschlossen werden.',
        'sys_check_sfc':'SFC läuft — Systemdateien werden geprüft…',
        'sys_check_dism':'DISM läuft — Windows-Image wird geprüft…',
        'sys_check_ok':'✓ Prüfung fertig — keine unreparierten Probleme gemeldet.',
        'sys_check_restart':'✓ Reparaturen fertig — Windows neu starten zum Abschluss.',
        'sys_check_fail':'Die Prüfung meldete unreparierte Probleme, oder die Admin-Freigabe wurde abgelehnt.',
        'sys_msix':'In der Microsoft-Store-Version nicht verfügbar.'},
 'fr': {'t_imgconv':'Convertisseur d’images','desc__t_imgconv':'Convertir et réduire plein d’images d’un coup',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Minuteur de concentration, visible sur la barre',
        't_syscheck':'Restauration & vérification système','desc__t_syscheck':'Point de restauration + scan SFC/DISM',
        'img_sub':'Plein d’images d’un coup — format, largeur max et qualité. Les originaux ne sont jamais touchés ; résultats dans un dossier « converted » à côté.',
        'img_choose':'Choisir des images…','img_none':'Aucune image choisie',
        'img_selected':'{n} images · {size} au total','img_width':'Largeur max','img_quality':'Qualité',
        'img_convert':'Convertir','img_converting':'Conversion {i}/{n}…',
        'img_done':'✓ Terminé — {n} images, {before} → {after} ({pct}%)',
        'img_failed':'{n} n’ont pas pu être converties (ignorées).',
        'pomo_sub':'Concentration, puis pause — le temps s’affiche aussi sur la barre PulseDeck. Cliquez la cellule pour revenir ici.',
        'pomo_focus':'Concentration','pomo_break':'Pause','pomo_start':'Démarrer','pomo_pause':'Pause',
        'pomo_resume':'Reprendre','pomo_reset':'Réinitialiser','pomo_ready':'Prêt à se concentrer',
        'pomo_focusing':'Concentration…','pomo_breaking':'C’est la pause','pomo_paused':'En pause',
        'pomo_done_focus':'Concentration terminée — pause !','pomo_done_break':'Pause terminée — un autre tour ?',
        'sys_sub':'Quand « quelque chose a cassé » — toujours avec confirmation et approbation admin, jamais en silence.',
        'sys_rp':'Point de restauration','sys_rp_desc':'Crée un point avant changements ou installations',
        'sys_rp_btn':'Créer','sys_rp_title':'Créer un point de restauration ?',
        'sys_rp_confirm':'Windows demandera une approbation admin. Rien d’autre ne change.',
        'sys_rp_done':'✓ Point de restauration créé.',
        'sys_rp_fail':'Création impossible — la Protection du système est peut-être désactivée, ou Windows n’en permet qu’un par jour.',
        'sys_check':'Vérification des fichiers système','sys_check_desc':'SFC + DISM — trouve et répare les fichiers Windows endommagés (long)',
        'sys_check_btn':'Vérifier','sys_check_title':'Lancer la vérification système ?',
        'sys_check_confirm':'Windows demandera une approbation admin. SFC et DISM peuvent prendre 10–30 minutes ; vous pouvez fermer ce panneau.',
        'sys_check_sfc':'SFC en cours — vérification des fichiers système…',
        'sys_check_dism':'DISM en cours — vérification de l’image Windows…',
        'sys_check_ok':'✓ Vérification terminée — aucun problème non réparé signalé.',
        'sys_check_restart':'✓ Réparations faites — redémarrez Windows pour finir.',
        'sys_check_fail':'La vérification a signalé des problèmes non réparés, ou l’approbation a été refusée.',
        'sys_msix':'Non disponible dans la version Microsoft Store.'},
 'it': {'t_imgconv':'Convertitore immagini','desc__t_imgconv':'Converti e riduci molte immagini insieme',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Timer di concentrazione, visibile sulla barra',
        't_syscheck':'Ripristino e controllo sistema','desc__t_syscheck':'Punto di ripristino + scansione SFC/DISM',
        'img_sub':'Molte immagini insieme — formato, larghezza massima e qualità. Gli originali non vengono toccati; risultati in una cartella «converted» accanto.',
        'img_choose':'Scegli immagini…','img_none':'Nessuna immagine scelta',
        'img_selected':'{n} immagini · {size} in totale','img_width':'Larghezza max','img_quality':'Qualità',
        'img_convert':'Converti','img_converting':'Conversione {i}/{n}…',
        'img_done':'✓ Fatto — {n} immagini, {before} → {after} ({pct}%)',
        'img_failed':'{n} non convertite (saltate).',
        'pomo_sub':'Concentrazione, poi pausa — il tempo si vede anche sulla barra PulseDeck. Clicca la cella per tornare qui.',
        'pomo_focus':'Concentrazione','pomo_break':'Pausa','pomo_start':'Avvia','pomo_pause':'Pausa',
        'pomo_resume':'Riprendi','pomo_reset':'Azzera','pomo_ready':'Pronto a concentrarti',
        'pomo_focusing':'Concentrazione…','pomo_breaking':'Tempo di pausa','pomo_paused':'In pausa',
        'pomo_done_focus':'Concentrazione finita — pausa!','pomo_done_break':'Pausa finita — un altro giro?',
        'sys_sub':'Quando «qualcosa si è rotto» — sempre con conferma e approvazione admin, mai in silenzio.',
        'sys_rp':'Punto di ripristino','sys_rp_desc':'Crea un punto prima di modifiche o installazioni',
        'sys_rp_btn':'Crea','sys_rp_title':'Creare un punto di ripristino?',
        'sys_rp_confirm':'Windows chiederà l’approvazione admin. Nient’altro cambia.',
        'sys_rp_done':'✓ Punto di ripristino creato.',
        'sys_rp_fail':'Impossibile crearlo — Protezione sistema forse disattivata, o Windows ne consente uno al giorno.',
        'sys_check':'Controllo file di sistema','sys_check_desc':'SFC + DISM — trova e ripara file Windows danneggiati (lungo)',
        'sys_check_btn':'Controlla','sys_check_title':'Avviare il controllo di sistema?',
        'sys_check_confirm':'Windows chiederà l’approvazione admin. SFC e DISM possono richiedere 10–30 minuti; puoi chiudere il pannello.',
        'sys_check_sfc':'SFC in corso — verifica file di sistema…',
        'sys_check_dism':'DISM in corso — controllo immagine Windows…',
        'sys_check_ok':'✓ Controllo completo — nessun problema non riparato segnalato.',
        'sys_check_restart':'✓ Riparazioni fatte — riavvia Windows per finire.',
        'sys_check_fail':'Il controllo ha segnalato problemi non riparati, o approvazione rifiutata.',
        'sys_msix':'Non disponibile nella versione Microsoft Store.'},
 'pt': {'t_imgconv':'Conversor de imagens','desc__t_imgconv':'Converter e reduzir muitas imagens de uma vez',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Temporizador de foco, visível na barra',
        't_syscheck':'Restauro e verificação do sistema','desc__t_syscheck':'Ponto de restauro + análise SFC/DISM',
        'img_sub':'Muitas imagens de uma vez — formato, largura máxima e qualidade. Os originais nunca são tocados; resultados numa pasta «converted» ao lado.',
        'img_choose':'Escolher imagens…','img_none':'Nenhuma imagem escolhida',
        'img_selected':'{n} imagens · {size} no total','img_width':'Largura máxima','img_quality':'Qualidade',
        'img_convert':'Converter','img_converting':'A converter {i}/{n}…',
        'img_done':'✓ Pronto — {n} imagens, {before} → {after} ({pct}%)',
        'img_failed':'{n} não foram convertidas (ignoradas).',
        'pomo_sub':'Foco e depois pausa — o tempo também aparece na barra do PulseDeck. Clica na célula para voltar aqui.',
        'pomo_focus':'Foco','pomo_break':'Pausa','pomo_start':'Iniciar','pomo_pause':'Pausa',
        'pomo_resume':'Continuar','pomo_reset':'Reiniciar','pomo_ready':'Pronto para focar',
        'pomo_focusing':'A focar…','pomo_breaking':'Hora da pausa','pomo_paused':'Em pausa',
        'pomo_done_focus':'Foco terminado — pausa!','pomo_done_break':'Pausa terminada — outra ronda?',
        'sys_sub':'Para quando «algo avariou» — sempre com confirmação e aprovação de administrador, nunca em silêncio.',
        'sys_rp':'Ponto de restauro','sys_rp_desc':'Cria um ponto antes de alterações ou instalações',
        'sys_rp_btn':'Criar','sys_rp_title':'Criar um ponto de restauro?',
        'sys_rp_confirm':'O Windows pedirá aprovação de administrador. Nada mais muda.',
        'sys_rp_done':'✓ Ponto de restauro criado.',
        'sys_rp_fail':'Não foi possível criar — a Proteção do Sistema pode estar desligada, ou o Windows permite só um por dia.',
        'sys_check':'Verificação de ficheiros do sistema','sys_check_desc':'SFC + DISM — encontra e repara ficheiros Windows danificados (demora)',
        'sys_check_btn':'Verificar','sys_check_title':'Iniciar a verificação do sistema?',
        'sys_check_confirm':'O Windows pedirá aprovação de administrador. SFC e DISM podem demorar 10–30 minutos; podes fechar este painel.',
        'sys_check_sfc':'SFC em curso — a verificar ficheiros do sistema…',
        'sys_check_dism':'DISM em curso — a verificar a imagem do Windows…',
        'sys_check_ok':'✓ Verificação completa — sem problemas por reparar.',
        'sys_check_restart':'✓ Reparações feitas — reinicia o Windows para terminar.',
        'sys_check_fail':'A verificação reportou problemas por reparar, ou a aprovação foi recusada.',
        'sys_msix':'Não disponível na versão Microsoft Store.'},
 'ru': {'t_imgconv':'Конвертер изображений','desc__t_imgconv':'Конвертировать и сжать много изображений сразу',
        't_pomodoro':'Pomodoro','desc__t_pomodoro':'Таймер фокуса, виден на панели',
        't_syscheck':'Восстановление и проверка системы','desc__t_syscheck':'Точка восстановления + сканирование SFC/DISM',
        'img_sub':'Много изображений сразу — формат, максимальная ширина и качество. Оригиналы не трогаются; результаты — в папку «converted» рядом.',
        'img_choose':'Выбрать изображения…','img_none':'Изображения ещё не выбраны',
        'img_selected':'{n} изображений · всего {size}','img_width':'Макс. ширина','img_quality':'Качество',
        'img_convert':'Конвертировать','img_converting':'Конвертация {i}/{n}…',
        'img_done':'✓ Готово — {n} изображений, {before} → {after} ({pct}%)',
        'img_failed':'{n} не удалось конвертировать (пропущены).',
        'pomo_sub':'Фокус, затем перерыв — время видно и на панели PulseDeck. Клик по ячейке вернёт сюда.',
        'pomo_focus':'Фокус','pomo_break':'Перерыв','pomo_start':'Старт','pomo_pause':'Пауза',
        'pomo_resume':'Продолжить','pomo_reset':'Сброс','pomo_ready':'Готово к фокусу',
        'pomo_focusing':'Фокус…','pomo_breaking':'Время перерыва','pomo_paused':'Пауза',
        'pomo_done_focus':'Фокус завершён — перерыв!','pomo_done_break':'Перерыв окончен — ещё раунд?',
        'sys_sub':'Когда «что-то сломалось» — всегда с подтверждением и запросом администратора, никогда молча.',
        'sys_rp':'Точка восстановления','sys_rp_desc':'Создаёт точку перед изменениями или установками',
        'sys_rp_btn':'Создать','sys_rp_title':'Создать точку восстановления?',
        'sys_rp_confirm':'Windows запросит подтверждение администратора. Больше ничего не меняется.',
        'sys_rp_done':'✓ Точка восстановления создана.',
        'sys_rp_fail':'Не удалось создать — защита системы может быть выключена, или Windows разрешает одну в день.',
        'sys_check':'Проверка системных файлов','sys_check_desc':'SFC + DISM — находит и исправляет повреждённые файлы Windows (долго)',
        'sys_check_btn':'Проверить','sys_check_title':'Запустить проверку системы?',
        'sys_check_confirm':'Windows запросит подтверждение администратора. SFC и DISM могут занять 10–30 минут; панель можно закрыть.',
        'sys_check_sfc':'SFC выполняется — проверка системных файлов…',
        'sys_check_dism':'DISM выполняется — проверка образа Windows…',
        'sys_check_ok':'✓ Проверка завершена — неисправленных проблем не отмечено.',
        'sys_check_restart':'✓ Исправления внесены — перезагрузите Windows.',
        'sys_check_fail':'Проверка сообщила о неисправленных проблемах, или подтверждение отклонено.',
        'sys_msix':'Недоступно в версии из Microsoft Store.'},
}.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# "Startup manager" hover hint — one consolidated list (Run keys + Startup
# folders) with orphan detection, vs. the OS's own startupapps page
_STARTUPLIST_DESC = {
 'en':'All auto-start entries in one list, with broken shortcuts flagged',
 'el':'Όλες οι καταχωρήσεις αυτόματης εκκίνησης σε μια λίστα, με σήμανση χαλασμένων',
 'es':'Todas las entradas de inicio en una lista, con accesos rotos marcados',
 'de':'Alle Autostart-Einträge in einer Liste, defekte Verknüpfungen markiert',
 'fr':'Toutes les entrées de démarrage réunies, avec les raccourcis cassés signalés',
 'it':'Tutte le voci di avvio in un elenco, con i collegamenti rotti segnalati',
 'pt':'Todas as entradas de arranque numa lista, com atalhos quebrados assinalados',
 'ru':'Все записи автозагрузки в одном списке, битые ярлыки помечены',
}
for _lng, _v in _STARTUPLIST_DESC.items():
    CUST_LABELS.setdefault(_lng, {})['desc__t_startuplist'] = _v

# ── Bar marker (icons vs text) labels (v2.8) ───────────────────────────
MARKER_I18N = {
 'en':{'bar_marker':'Bar marker','marker_icon':'Icons','marker_text':'Text'},
 'el':{'bar_marker':'Μπάρα','marker_icon':'Εικονίδια','marker_text':'Κείμενο'},
 'es':{'bar_marker':'Barra','marker_icon':'Iconos','marker_text':'Texto'},
 'de':{'bar_marker':'Leiste','marker_icon':'Symbole','marker_text':'Text'},
 'fr':{'bar_marker':'Barre','marker_icon':'Icônes','marker_text':'Texte'},
 'it':{'bar_marker':'Barra','marker_icon':'Icone','marker_text':'Testo'},
 'pt':{'bar_marker':'Barra','marker_icon':'Ícones','marker_text':'Texto'},
 'ru':{'bar_marker':'Панель','marker_icon':'Значки','marker_text':'Текст'},
}
for _lng, _d in MARKER_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# "Rate" — Store review link (tray menu uses T, About tab uses CUST_LABELS)
_RATE = {'en':'Rate','el':'Αξιολόγηση','es':'Valorar','de':'Bewerten',
         'fr':'Noter','it':'Valuta','pt':'Avaliar','ru':'Оценить'}
for _lng, _v in _RATE.items():
    CUST_LABELS.setdefault(_lng, {})['rate'] = _v
    if _lng in T:
        T[_lng]['rate'] = _v

# ── Weather location settings (moved into Appearance from the old tray) ──
WEATHER_I18N = {
 'en':{'weather_lbl':'Weather','weather_city':'Weather city','weather_city_hint':'Leave empty to locate automatically (Windows Location if allowed, otherwise by IP).',
       'weather_auto':'Auto (by IP)','weather_loc_btn':'Windows location settings'},
 'el':{'weather_lbl':'Καιρός','weather_city':'Πόλη καιρού','weather_city_hint':'Άφησέ το κενό για αυτόματο εντοπισμό (Τοποθεσία Windows αν επιτρέπεται, αλλιώς μέσω IP).',
       'weather_auto':'Αυτόματα (μέσω IP)','weather_loc_btn':'Ρυθμίσεις τοποθεσίας των Windows'},
 'es':{'weather_lbl':'Tiempo','weather_city':'Ciudad del tiempo','weather_city_hint':'Déjalo vacío para localizar automáticamente (Ubicación de Windows si está permitida, o por IP).',
       'weather_auto':'Automático (por IP)','weather_loc_btn':'Configuración de ubicación de Windows'},
 'de':{'weather_lbl':'Wetter','weather_city':'Wetter-Stadt','weather_city_hint':'Leer lassen für automatische Ortung (Windows-Standort falls erlaubt, sonst per IP).',
       'weather_auto':'Automatisch (per IP)','weather_loc_btn':'Windows-Standorteinstellungen'},
 'fr':{'weather_lbl':'Météo','weather_city':'Ville météo','weather_city_hint':'Laissez vide pour localiser automatiquement (localisation Windows si autorisée, sinon par IP).',
       'weather_auto':'Automatique (par IP)','weather_loc_btn':'Paramètres de localisation Windows'},
 'it':{'weather_lbl':'Meteo','weather_city':'Città meteo','weather_city_hint':'Lascia vuoto per la localizzazione automatica (Posizione di Windows se consentita, altrimenti via IP).',
       'weather_auto':'Automatico (via IP)','weather_loc_btn':'Impostazioni posizione di Windows'},
 'pt':{'weather_lbl':'Tempo','weather_city':'Cidade do tempo','weather_city_hint':'Deixe vazio para localizar automaticamente (Localização do Windows se permitida, senão por IP).',
       'weather_auto':'Automático (por IP)','weather_loc_btn':'Definições de localização do Windows'},
 'ru':{'weather_lbl':'Погода','weather_city':'Город погоды','weather_city_hint':'Оставьте пустым для автоопределения (службы геолокации Windows, иначе по IP).',
       'weather_auto':'Автоматически (по IP)','weather_loc_btn':'Настройки местоположения Windows'},
}
for _lng, _d in WEATHER_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── History / data usage / drive health labels (v2.12) ────────────────
HISTORY_I18N = {
 'en':{'history':'History','hist_1h':'1 hour','hist_24h':'24 hours','hist_7d':'7 days',
       'hist_collecting':'Collecting… one point is recorded every minute, so the graph fills in as PulseDeck runs.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Network',
       'hist_avg':'avg','hist_peak':'peak','hist_gpu_off':'GPU metric is switched off',
       'hist_gap_note':'Gaps are times PulseDeck was not running.',
       'usage_lbl':'Data usage','usage_today':'Today','usage_month':'This month',
       'usage_last30':'Last 30 days','usage_up':'Up','usage_down':'Down','usage_total':'Total',
       'usage_cap':'Monthly limit','usage_cap_off':'Off','usage_cap_set':'Set limit…',
       'usage_cap_hint':'Warn me when I get close to a monthly data limit. 0 = off.',
       'usage_cap_ask':'Monthly limit in GB (0 = off):',
       'usage_alert_t':'Data limit','usage_alert_b':'{pct}% of your {cap} GB monthly limit used',
       'sys_health':'Drive health','health_temp':'Temperature','health_wear':'Wear',
       'health_hours':'Powered on','health_admin':'Temperature and wear need administrator rights'},
 'el':{'history':'Ιστορικό','hist_1h':'1 ώρα','hist_24h':'24 ώρες','hist_7d':'7 ημέρες',
       'hist_collecting':'Συλλογή δεδομένων… καταγράφεται ένα σημείο ανά λεπτό, οπότε το γράφημα γεμίζει όσο τρέχει το PulseDeck.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Δίκτυο',
       'hist_avg':'μέσος','hist_peak':'κορυφή','hist_gpu_off':'Η μέτρηση GPU είναι κλειστή',
       'hist_gap_note':'Τα κενά είναι ώρες που το PulseDeck δεν έτρεχε.',
       'usage_lbl':'Όγκος δεδομένων','usage_today':'Σήμερα','usage_month':'Αυτόν τον μήνα',
       'usage_last30':'Τελευταίες 30 ημέρες','usage_up':'Ανέβασμα','usage_down':'Κατέβασμα','usage_total':'Σύνολο',
       'usage_cap':'Μηνιαίο όριο','usage_cap_off':'Ανενεργό','usage_cap_set':'Ορισμός ορίου…',
       'usage_cap_hint':'Ειδοποίησέ με όταν πλησιάζω ένα μηνιαίο όριο δεδομένων. 0 = ανενεργό.',
       'usage_cap_ask':'Μηνιαίο όριο σε GB (0 = ανενεργό):',
       'usage_alert_t':'Όριο δεδομένων','usage_alert_b':'Χρησιμοποιήθηκε {pct}% από το μηνιαίο όριο των {cap} GB',
       'sys_health':'Υγεία δίσκων','health_temp':'Θερμοκρασία','health_wear':'Φθορά',
       'health_hours':'Ώρες λειτουργίας','health_admin':'Η θερμοκρασία και η φθορά θέλουν δικαιώματα διαχειριστή'},
 'es':{'history':'Historial','hist_1h':'1 hora','hist_24h':'24 horas','hist_7d':'7 días',
       'hist_collecting':'Recopilando… se registra un punto por minuto, así que el gráfico se llena mientras PulseDeck funciona.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Red',
       'hist_avg':'media','hist_peak':'pico','hist_gpu_off':'La métrica de GPU está desactivada',
       'hist_gap_note':'Los huecos son periodos en los que PulseDeck no estaba en marcha.',
       'usage_lbl':'Uso de datos','usage_today':'Hoy','usage_month':'Este mes',
       'usage_last30':'Últimos 30 días','usage_up':'Subida','usage_down':'Bajada','usage_total':'Total',
       'usage_cap':'Límite mensual','usage_cap_off':'Desactivado','usage_cap_set':'Definir límite…',
       'usage_cap_hint':'Avísame cuando me acerque a un límite mensual de datos. 0 = desactivado.',
       'usage_cap_ask':'Límite mensual en GB (0 = desactivado):',
       'usage_alert_t':'Límite de datos','usage_alert_b':'Usado el {pct}% de tu límite mensual de {cap} GB',
       'sys_health':'Estado de las unidades','health_temp':'Temperatura','health_wear':'Desgaste',
       'health_hours':'Horas encendido','health_admin':'La temperatura y el desgaste requieren permisos de administrador'},
 'de':{'history':'Verlauf','hist_1h':'1 Stunde','hist_24h':'24 Stunden','hist_7d':'7 Tage',
       'hist_collecting':'Sammelt Daten… jede Minute wird ein Punkt gespeichert, das Diagramm füllt sich also im Laufe der Zeit.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Netzwerk',
       'hist_avg':'Ø','hist_peak':'Spitze','hist_gpu_off':'GPU-Messung ist ausgeschaltet',
       'hist_gap_note':'Lücken sind Zeiten, in denen PulseDeck nicht lief.',
       'usage_lbl':'Datenverbrauch','usage_today':'Heute','usage_month':'Diesen Monat',
       'usage_last30':'Letzte 30 Tage','usage_up':'Upload','usage_down':'Download','usage_total':'Gesamt',
       'usage_cap':'Monatslimit','usage_cap_off':'Aus','usage_cap_set':'Limit festlegen…',
       'usage_cap_hint':'Warnen, wenn ich einem monatlichen Datenlimit nahekomme. 0 = aus.',
       'usage_cap_ask':'Monatslimit in GB (0 = aus):',
       'usage_alert_t':'Datenlimit','usage_alert_b':'{pct}% deines Monatslimits von {cap} GB verbraucht',
       'sys_health':'Laufwerkszustand','health_temp':'Temperatur','health_wear':'Verschleiß',
       'health_hours':'Betriebsstunden','health_admin':'Temperatur und Verschleiß erfordern Administratorrechte'},
 'fr':{'history':'Historique','hist_1h':'1 heure','hist_24h':'24 heures','hist_7d':'7 jours',
       'hist_collecting':'Collecte en cours… un point est enregistré chaque minute, le graphique se remplit donc au fil du temps.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Réseau',
       'hist_avg':'moy.','hist_peak':'pic','hist_gpu_off':'La mesure GPU est désactivée',
       'hist_gap_note':'Les trous correspondent aux périodes où PulseDeck ne tournait pas.',
       'usage_lbl':'Consommation de données','usage_today':'Aujourd’hui','usage_month':'Ce mois-ci',
       'usage_last30':'30 derniers jours','usage_up':'Envoi','usage_down':'Réception','usage_total':'Total',
       'usage_cap':'Limite mensuelle','usage_cap_off':'Désactivée','usage_cap_set':'Définir la limite…',
       'usage_cap_hint':'M’avertir quand j’approche d’une limite mensuelle de données. 0 = désactivé.',
       'usage_cap_ask':'Limite mensuelle en Go (0 = désactivée) :',
       'usage_alert_t':'Limite de données','usage_alert_b':'{pct}% de votre limite mensuelle de {cap} Go utilisés',
       'sys_health':'État des disques','health_temp':'Température','health_wear':'Usure',
       'health_hours':'Heures de fonctionnement','health_admin':'La température et l’usure nécessitent des droits administrateur'},
 'it':{'history':'Cronologia','hist_1h':'1 ora','hist_24h':'24 ore','hist_7d':'7 giorni',
       'hist_collecting':'Raccolta dati… viene registrato un punto al minuto, quindi il grafico si riempie mentre PulseDeck è in funzione.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Rete',
       'hist_avg':'media','hist_peak':'picco','hist_gpu_off':'La misurazione GPU è disattivata',
       'hist_gap_note':'Gli spazi vuoti sono periodi in cui PulseDeck non era in esecuzione.',
       'usage_lbl':'Consumo dati','usage_today':'Oggi','usage_month':'Questo mese',
       'usage_last30':'Ultimi 30 giorni','usage_up':'Upload','usage_down':'Download','usage_total':'Totale',
       'usage_cap':'Limite mensile','usage_cap_off':'Disattivato','usage_cap_set':'Imposta limite…',
       'usage_cap_hint':'Avvisami quando mi avvicino a un limite mensile di dati. 0 = disattivato.',
       'usage_cap_ask':'Limite mensile in GB (0 = disattivato):',
       'usage_alert_t':'Limite dati','usage_alert_b':'Usato il {pct}% del limite mensile di {cap} GB',
       'sys_health':'Salute dei dischi','health_temp':'Temperatura','health_wear':'Usura',
       'health_hours':'Ore di accensione','health_admin':'Temperatura e usura richiedono i diritti di amministratore'},
 'pt':{'history':'Histórico','hist_1h':'1 hora','hist_24h':'24 horas','hist_7d':'7 dias',
       'hist_collecting':'A recolher dados… é gravado um ponto por minuto, por isso o gráfico enche-se enquanto o PulseDeck corre.',
       'hist_cpu':'CPU','hist_ram':'RAM','hist_gpu':'GPU','hist_net':'Rede',
       'hist_avg':'média','hist_peak':'pico','hist_gpu_off':'A métrica de GPU está desligada',
       'hist_gap_note':'As falhas são períodos em que o PulseDeck não estava a correr.',
       'usage_lbl':'Consumo de dados','usage_today':'Hoje','usage_month':'Este mês',
       'usage_last30':'Últimos 30 dias','usage_up':'Envio','usage_down':'Receção','usage_total':'Total',
       'usage_cap':'Limite mensal','usage_cap_off':'Desligado','usage_cap_set':'Definir limite…',
       'usage_cap_hint':'Avisar quando estiver perto de um limite mensal de dados. 0 = desligado.',
       'usage_cap_ask':'Limite mensal em GB (0 = desligado):',
       'usage_alert_t':'Limite de dados','usage_alert_b':'{pct}% do seu limite mensal de {cap} GB usado',
       'sys_health':'Estado dos discos','health_temp':'Temperatura','health_wear':'Desgaste',
       'health_hours':'Horas ligado','health_admin':'A temperatura e o desgaste requerem direitos de administrador'},
 'ru':{'history':'История','hist_1h':'1 час','hist_24h':'24 часа','hist_7d':'7 дней',
       'hist_collecting':'Сбор данных… точка записывается раз в минуту, поэтому график заполняется по мере работы PulseDeck.',
       'hist_cpu':'ЦП','hist_ram':'ОЗУ','hist_gpu':'GPU','hist_net':'Сеть',
       'hist_avg':'сред.','hist_peak':'пик','hist_gpu_off':'Метрика GPU отключена',
       'hist_gap_note':'Пропуски — это время, когда PulseDeck не был запущен.',
       'usage_lbl':'Расход трафика','usage_today':'Сегодня','usage_month':'В этом месяце',
       'usage_last30':'Последние 30 дней','usage_up':'Отдано','usage_down':'Принято','usage_total':'Всего',
       'usage_cap':'Месячный лимит','usage_cap_off':'Выкл.','usage_cap_set':'Задать лимит…',
       'usage_cap_hint':'Предупреждать при приближении к месячному лимиту трафика. 0 = выключено.',
       'usage_cap_ask':'Месячный лимит в ГБ (0 = выключено):',
       'usage_alert_t':'Лимит трафика','usage_alert_b':'Израсходовано {pct}% месячного лимита в {cap} ГБ',
       'sys_health':'Состояние дисков','health_temp':'Температура','health_wear':'Износ',
       'health_hours':'Наработка','health_admin':'Температура и износ требуют прав администратора'},
}
for _lng, _d in HISTORY_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Diagnostics labels (v2.8.2) ───────────────────────────────────────
DIAG_I18N = {
 'en':{'run_diag':'Run diagnostics','diag_done':'{ok}/{n} OK · copied to clipboard',
       'diag_fail':'Diagnostics failed','diag_hint':'Paste this in a bug report so we can help.'},
 'el':{'run_diag':'Εκτέλεση διαγνωστικών','diag_done':'{ok}/{n} OK · αντιγράφηκε',
       'diag_fail':'Αποτυχία διαγνωστικών','diag_hint':'Επικόλλησέ το σε αναφορά σφάλματος για να βοηθήσουμε.'},
 'es':{'run_diag':'Ejecutar diagnóstico','diag_done':'{ok}/{n} OK · copiado al portapapeles',
       'diag_fail':'Diagnóstico falló','diag_hint':'Pégalo en un informe de error para ayudarte.'},
 'de':{'run_diag':'Diagnose ausführen','diag_done':'{ok}/{n} OK · in Zwischenablage',
       'diag_fail':'Diagnose fehlgeschlagen','diag_hint':'Füge dies in einen Fehlerbericht ein.'},
 'fr':{'run_diag':'Lancer le diagnostic','diag_done':'{ok}/{n} OK · copié dans le presse-papiers',
       'diag_fail':'Diagnostic échoué','diag_hint':'Collez ceci dans un rapport de bug.'},
 'it':{'run_diag':'Esegui diagnostica','diag_done':'{ok}/{n} OK · copiato negli appunti',
       'diag_fail':'Diagnostica fallita','diag_hint':'Incollalo in una segnalazione di bug.'},
 'pt':{'run_diag':'Executar diagnóstico','diag_done':'{ok}/{n} OK · copiado para a área',
       'diag_fail':'Diagnóstico falhou','diag_hint':'Cole isto num relatório de erro.'},
 'ru':{'run_diag':'Запустить диагностику','diag_done':'{ok}/{n} OK · скопировано',
       'diag_fail':'Диагностика не удалась','diag_hint':'Вставьте это в отчёт об ошибке.'},
}
for _lng, _d in DIAG_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── More tools (GPU reset, lock, restart Explorer, hibernate, sound, …) ──
NEW_TOOLS_I18N = {
 'en':{'t_gpureset':'Reset GPU driver','t_explorer':'Restart Explorer',
       't_hibernate':'Hibernate now','t_lock':'Lock screen',
       't_sound':'Sound devices','t_micpriv':'Microphone privacy',
       't_campriv':'Camera privacy','t_proxy':'Proxy settings','t_vpn':'VPN',
       't_classicmenu':'Classic right-click menu',
       'desc__t_classicmenu':'Toggle the Windows 10 style context menu',
       'cf_ctx_on':'Switch to the classic (Windows 10) right-click menu? Explorer will restart.',
       'cf_ctx_off':'Restore the Windows 11 right-click menu? Explorer will restart.',
       'tt_ctx_on':'Classic right-click menu enabled ✓',
       'tt_ctx_off':'Windows 11 right-click menu restored ✓',
       'desc__t_gpureset':'Recover from a frozen GPU (Win+Ctrl+Shift+B)',
       'desc__t_explorer':'Refresh the taskbar & desktop',
       'desc__t_hibernate':'Save your session and power off',
       'desc__t_lock':'Lock the workstation (Win+L)',
       'desc__t_sound':'Playback / recording devices',
       'desc__t_micpriv':'Which apps can use the microphone',
       'desc__t_campriv':'Which apps can use the camera',
       'desc__t_proxy':'Manual / automatic proxy', 'desc__t_vpn':'VPN connections',
       'cf_gpu':'Reset the graphics driver? The screen will briefly black out — no data is lost.',
       'cf_expl':'Restart Explorer? Open File Explorer windows will close.',
       'cf_hib':'Hibernate the PC now? Your open work is saved.'},
 'el':{'t_gpureset':'Reset GPU driver','t_explorer':'Επανεκκίνηση Explorer',
       't_hibernate':'Αδρανοποίηση','t_lock':'Κλείδωμα οθόνης',
       't_sound':'Συσκευές ήχου','t_micpriv':'Απόρρητο μικροφώνου',
       't_campriv':'Απόρρητο κάμερας','t_proxy':'Ρυθμίσεις proxy','t_vpn':'VPN',
       't_classicmenu':'Κλασικό δεξί κλικ (Win10)',
       'desc__t_classicmenu':'Εναλλαγή στο μενού δεξιού κλικ τύπου Windows 10',
       'cf_ctx_on':'Αλλαγή στο κλασικό (Windows 10) μενού δεξιού κλικ; Θα γίνει επανεκκίνηση του Explorer.',
       'cf_ctx_off':'Επαναφορά του μενού δεξιού κλικ των Windows 11; Θα γίνει επανεκκίνηση του Explorer.',
       'tt_ctx_on':'Ενεργοποιήθηκε το κλασικό μενού ✓',
       'tt_ctx_off':'Επαναφέρθηκε το μενού των Windows 11 ✓',
       'desc__t_gpureset':'Επαναφορά κολλημένης GPU (Win+Ctrl+Shift+B)',
       'desc__t_explorer':'Ανανέωση μπάρας & επιφάνειας εργασίας',
       'desc__t_hibernate':'Αποθήκευση συνεδρίας και απενεργοποίηση',
       'desc__t_lock':'Κλείδωμα σταθμού (Win+L)',
       'desc__t_sound':'Συσκευές αναπαραγωγής / εγγραφής',
       'desc__t_micpriv':'Ποιες εφαρμογές χρησιμοποιούν το μικρόφωνο',
       'desc__t_campriv':'Ποιες εφαρμογές χρησιμοποιούν την κάμερα',
       'desc__t_proxy':'Χειροκίνητο / αυτόματο proxy','desc__t_vpn':'Συνδέσεις VPN',
       'cf_gpu':'Επαναφορά οδηγού γραφικών; Η οθόνη θα μαυρίσει στιγμιαία — δεν χάνεται τίποτα.',
       'cf_expl':'Επανεκκίνηση Explorer; Τα ανοιχτά παράθυρα του File Explorer θα κλείσουν.',
       'cf_hib':'Αδρανοποίηση τώρα; Η εργασία σου αποθηκεύεται.'},
 'es':{'t_gpureset':'Reset GPU driver','t_explorer':'Reiniciar Explorer',
       't_hibernate':'Hibernar ahora','t_lock':'Bloquear pantalla',
       't_sound':'Dispositivos de sonido','t_micpriv':'Privacidad del micrófono',
       't_campriv':'Privacidad de la cámara','t_proxy':'Proxy','t_vpn':'VPN',
       't_classicmenu':'Menú clásico (clic derecho)',
       'desc__t_gpureset':'Recupera una GPU congelada (Win+Ctrl+Shift+B)',
       'desc__t_explorer':'Refrescar barra y escritorio',
       'desc__t_hibernate':'Guarda la sesión y apaga','desc__t_lock':'Bloquear (Win+L)',
       'desc__t_sound':'Reproducción / grabación',
       'desc__t_micpriv':'Apps con acceso al micrófono',
       'desc__t_campriv':'Apps con acceso a la cámara',
       'desc__t_proxy':'Proxy manual / automático','desc__t_vpn':'Conexiones VPN',
       'cf_gpu':'¿Reiniciar el controlador de gráficos? La pantalla parpadeará — no se pierden datos.',
       'cf_expl':'¿Reiniciar Explorer? Las ventanas abiertas se cerrarán.',
       'cf_hib':'¿Hibernar ahora? Tu trabajo se guarda.'},
 'de':{'t_gpureset':'GPU-Treiber zurücksetzen','t_explorer':'Explorer neu starten',
       't_hibernate':'Ruhezustand','t_lock':'Bildschirm sperren',
       't_sound':'Audiogeräte','t_micpriv':'Mikrofon-Privatsphäre',
       't_campriv':'Kamera-Privatsphäre','t_proxy':'Proxy','t_vpn':'VPN',
       't_classicmenu':'Klassisches Rechtsklickmenü',
       'desc__t_gpureset':'Hängende GPU zurücksetzen (Win+Strg+Umsch+B)',
       'desc__t_explorer':'Taskleiste & Desktop aktualisieren',
       'desc__t_hibernate':'Sitzung speichern und ausschalten',
       'desc__t_lock':'Arbeitsplatz sperren (Win+L)',
       'desc__t_sound':'Wiedergabe / Aufnahme',
       'desc__t_micpriv':'Welche Apps das Mikrofon nutzen',
       'desc__t_campriv':'Welche Apps die Kamera nutzen',
       'desc__t_proxy':'Manueller / automatischer Proxy','desc__t_vpn':'VPN-Verbindungen',
       'cf_gpu':'Grafiktreiber zurücksetzen? Der Bildschirm wird kurz schwarz — keine Daten gehen verloren.',
       'cf_expl':'Explorer neu starten? Offene Fenster werden geschlossen.',
       'cf_hib':'PC jetzt in Ruhezustand? Ihre Arbeit wird gespeichert.'},
 'fr':{'t_gpureset':'Réinitialiser le pilote GPU','t_explorer':'Redémarrer Explorer',
       't_hibernate':'Veille prolongée','t_lock':'Verrouiller',
       't_sound':'Périphériques audio','t_micpriv':'Confidentialité micro',
       't_campriv':'Confidentialité caméra','t_proxy':'Proxy','t_vpn':'VPN',
       't_classicmenu':'Menu clic droit classique',
       'desc__t_gpureset':'Récupérer une GPU figée (Win+Ctrl+Maj+B)',
       'desc__t_explorer':'Actualiser barre et bureau',
       'desc__t_hibernate':'Enregistre la session et éteint',
       'desc__t_lock':'Verrouiller (Win+L)',
       'desc__t_sound':'Lecture / enregistrement',
       'desc__t_micpriv':'Applications utilisant le micro',
       'desc__t_campriv':'Applications utilisant la caméra',
       'desc__t_proxy':'Proxy manuel / automatique','desc__t_vpn':'Connexions VPN',
       'cf_gpu':'Réinitialiser le pilote graphique ? L\'écran clignote — aucune donnée perdue.',
       'cf_expl':'Redémarrer Explorer ? Les fenêtres ouvertes se fermeront.',
       'cf_hib':'Mettre en veille prolongée ? Votre travail est sauvegardé.'},
 'it':{'t_gpureset':'Reset driver GPU','t_explorer':'Riavvia Explorer',
       't_hibernate':'Sospensione','t_lock':'Blocca schermo',
       't_sound':'Dispositivi audio','t_micpriv':'Privacy microfono',
       't_campriv':'Privacy fotocamera','t_proxy':'Proxy','t_vpn':'VPN',
       't_classicmenu':'Menu classico (tasto destro)',
       'desc__t_gpureset':'Recupera GPU bloccata (Win+Ctrl+Maiusc+B)',
       'desc__t_explorer':'Aggiorna barra e desktop',
       'desc__t_hibernate':'Salva sessione e spegne',
       'desc__t_lock':'Blocca (Win+L)','desc__t_sound':'Riproduzione / registrazione',
       'desc__t_micpriv':'App che usano il microfono',
       'desc__t_campriv':'App che usano la fotocamera',
       'desc__t_proxy':'Proxy manuale / automatico','desc__t_vpn':'Connessioni VPN',
       'cf_gpu':'Resettare il driver grafico? Lo schermo lampeggia — nessun dato perso.',
       'cf_expl':'Riavviare Explorer? Le finestre aperte si chiuderanno.',
       'cf_hib':'Sospendere ora? Il tuo lavoro viene salvato.'},
 'pt':{'t_gpureset':'Reset driver GPU','t_explorer':'Reiniciar Explorer',
       't_hibernate':'Hibernar agora','t_lock':'Bloquear ecrã',
       't_sound':'Dispositivos de som','t_micpriv':'Privacidade do microfone',
       't_campriv':'Privacidade da câmara','t_proxy':'Proxy','t_vpn':'VPN',
       't_classicmenu':'Menu clássico (clique direito)',
       'desc__t_gpureset':'Recupera GPU bloqueada (Win+Ctrl+Shift+B)',
       'desc__t_explorer':'Atualizar barra e ambiente',
       'desc__t_hibernate':'Guarda a sessão e desliga',
       'desc__t_lock':'Bloquear (Win+L)','desc__t_sound':'Reprodução / gravação',
       'desc__t_micpriv':'Apps que usam o microfone',
       'desc__t_campriv':'Apps que usam a câmara',
       'desc__t_proxy':'Proxy manual / automático','desc__t_vpn':'Ligações VPN',
       'cf_gpu':'Reiniciar o driver gráfico? O ecrã pisca — não se perdem dados.',
       'cf_expl':'Reiniciar o Explorer? As janelas abertas serão fechadas.',
       'cf_hib':'Hibernar agora? O seu trabalho é guardado.'},
 'ru':{'t_gpureset':'Сброс GPU','t_explorer':'Перезапуск Explorer',
       't_hibernate':'Гибернация','t_lock':'Блокировка экрана',
       't_sound':'Звуковые устройства','t_micpriv':'Конфиденциальность микрофона',
       't_campriv':'Конфиденциальность камеры','t_proxy':'Прокси','t_vpn':'VPN',
       't_classicmenu':'Классическое меню ПКМ',
       'desc__t_gpureset':'Восстановить зависшую GPU (Win+Ctrl+Shift+B)',
       'desc__t_explorer':'Обновить панель и рабочий стол',
       'desc__t_hibernate':'Сохранить сеанс и выключить',
       'desc__t_lock':'Блокировать (Win+L)',
       'desc__t_sound':'Воспроизведение / запись',
       'desc__t_micpriv':'Какие приложения используют микрофон',
       'desc__t_campriv':'Какие приложения используют камеру',
       'desc__t_proxy':'Ручной / автоматический прокси','desc__t_vpn':'VPN-подключения',
       'cf_gpu':'Сбросить графический драйвер? Экран мигнёт — данные не теряются.',
       'cf_expl':'Перезапустить Explorer? Открытые окна закроются.',
       'cf_hib':'Включить гибернацию? Ваша работа сохраняется.'},
}
for _lng, _d in NEW_TOOLS_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── v2.9 feature strings for the remaining languages (en/el already defined
#    inline above). Values use double quotes so apostrophes need no escaping. ──
NEW_V29_I18N = {
 'es': {
   'sys_machine':"Sistema", 'sys_battery':"Batería", 'sys_battreport':"Informe de batería", 'sys_drives':"Discos",
   'sys_security':"Seguridad", 'sys_summary':"Resumen", 'sys_advanced':"Avanzado",
   'hide_fs':"Ocultar cuando una app pasa a pantalla completa",
   'desc__t_classicmenu':"Alternar el menú contextual estilo Windows 10",
   'cf_ctx_on':"¿Cambiar al menú contextual clásico (Windows 10)? Se reiniciará el Explorador.",
   'cf_ctx_off':"¿Restaurar el menú contextual de Windows 11? Se reiniciará el Explorador.",
   'tt_ctx_on':"Menú clásico activado ✓", 'tt_ctx_off':"Menú de Windows 11 restaurado ✓",
   'su_sub':"Accesos directos a paneles avanzados y normalmente ocultos de Windows.",
   'su_god':"God Mode", 'su_god_d':"Todas las tareas del Panel de control en una lista",
   'su_dev':"Modo de desarrollador", 'su_dev_d':"Abrir Configuración → Para desarrolladores",
   'su_msconfig':"Configuración del sistema", 'su_msconfig_d':"msconfig — arranque, servicios, inicio",
   'su_regedit':"Editor del Registro", 'su_regedit_d':"regedit — editar el Registro de Windows (¡cuidado!)",
   'su_gpedit':"Editor de directivas de grupo", 'su_gpedit_d':"gpedit.msc — directivas locales (ediciones Pro)",
   'su_services':"Servicios", 'su_services_d':"services.msc — iniciar/detener servicios de Windows",
   'su_startup':"Carpeta de inicio", 'su_startup_d':"shell:startup — apps que se abren al iniciar sesión",
   'su_sys32':"Carpeta System32", 'su_sys32_d':"Abrir el directorio System32 de Windows",
 },
 'de': {
   'sys_machine':"System", 'sys_battery':"Akku", 'sys_battreport':"Akkubericht", 'sys_drives':"Laufwerke",
   'sys_security':"Sicherheit", 'sys_summary':"Übersicht", 'sys_advanced':"Erweitert",
   'hide_fs':"Ausblenden, wenn eine App in den Vollbildmodus wechselt",
   'desc__t_classicmenu':"Klassisches Kontextmenü (Windows 10) umschalten",
   'cf_ctx_on':"Zum klassischen (Windows 10) Kontextmenü wechseln? Der Explorer wird neu gestartet.",
   'cf_ctx_off':"Das Windows-11-Kontextmenü wiederherstellen? Der Explorer wird neu gestartet.",
   'tt_ctx_on':"Klassisches Menü aktiviert ✓", 'tt_ctx_off':"Windows-11-Menü wiederhergestellt ✓",
   'su_sub':"Verknüpfungen zu erweiterten, normalerweise versteckten Windows-Bereichen.",
   'su_god':"God Mode", 'su_god_d':"Alle Systemsteuerungs-Aufgaben in einer Liste",
   'su_dev':"Entwicklermodus", 'su_dev_d':"Einstellungen → Für Entwickler öffnen",
   'su_msconfig':"Systemkonfiguration", 'su_msconfig_d':"msconfig — Start, Dienste, Autostart",
   'su_regedit':"Registrierungs-Editor", 'su_regedit_d':"regedit — Windows-Registry bearbeiten (Vorsicht!)",
   'su_gpedit':"Gruppenrichtlinien-Editor", 'su_gpedit_d':"gpedit.msc — lokale Richtlinien (Pro-Editionen)",
   'su_services':"Dienste", 'su_services_d':"services.msc — Windows-Dienste starten/stoppen",
   'su_startup':"Autostart-Ordner", 'su_startup_d':"shell:startup — Apps, die bei der Anmeldung starten",
   'su_sys32':"System32-Ordner", 'su_sys32_d':"Windows-System32-Verzeichnis öffnen",
 },
 'fr': {
   'sys_machine':"Système", 'sys_battery':"Batterie", 'sys_battreport':"Rapport de batterie", 'sys_drives':"Disques",
   'sys_security':"Sécurité", 'sys_summary':"Résumé", 'sys_advanced':"Avancé",
   'hide_fs':"Masquer quand une appli passe en plein écran",
   'desc__t_classicmenu':"Basculer le menu contextuel style Windows 10",
   'cf_ctx_on':"Passer au menu contextuel classique (Windows 10) ? L'Explorateur redémarrera.",
   'cf_ctx_off':"Restaurer le menu contextuel de Windows 11 ? L'Explorateur redémarrera.",
   'tt_ctx_on':"Menu classique activé ✓", 'tt_ctx_off':"Menu Windows 11 restauré ✓",
   'su_sub':"Raccourcis vers des panneaux Windows avancés, normalement cachés.",
   'su_god':"God Mode", 'su_god_d':"Toutes les tâches du Panneau de configuration en une liste",
   'su_dev':"Mode développeur", 'su_dev_d':"Ouvrir Paramètres → Pour les développeurs",
   'su_msconfig':"Configuration du système", 'su_msconfig_d':"msconfig — démarrage, services, applications",
   'su_regedit':"Éditeur du Registre", 'su_regedit_d':"regedit — modifier le Registre Windows (prudence !)",
   'su_gpedit':"Éditeur de stratégie de groupe", 'su_gpedit_d':"gpedit.msc — stratégies locales (éditions Pro)",
   'su_services':"Services", 'su_services_d':"services.msc — démarrer/arrêter les services Windows",
   'su_startup':"Dossier de démarrage", 'su_startup_d':"shell:startup — applis lancées à la connexion",
   'su_sys32':"Dossier System32", 'su_sys32_d':"Ouvrir le répertoire System32 de Windows",
 },
 'it': {
   'sys_machine':"Sistema", 'sys_battery':"Batteria", 'sys_battreport':"Rapporto batteria", 'sys_drives':"Dischi",
   'sys_security':"Sicurezza", 'sys_summary':"Riepilogo", 'sys_advanced':"Avanzate",
   'hide_fs':"Nascondi quando un'app va a schermo intero",
   'desc__t_classicmenu':"Attiva/disattiva il menu contestuale stile Windows 10",
   'cf_ctx_on':"Passare al menu contestuale classico (Windows 10)? Explorer verrà riavviato.",
   'cf_ctx_off':"Ripristinare il menu contestuale di Windows 11? Explorer verrà riavviato.",
   'tt_ctx_on':"Menu classico attivato ✓", 'tt_ctx_off':"Menu di Windows 11 ripristinato ✓",
   'su_sub':"Scorciatoie verso pannelli avanzati e solitamente nascosti di Windows.",
   'su_god':"God Mode", 'su_god_d':"Tutte le attività del Pannello di controllo in un elenco",
   'su_dev':"Modalità sviluppatore", 'su_dev_d':"Apri Impostazioni → Per gli sviluppatori",
   'su_msconfig':"Configurazione di sistema", 'su_msconfig_d':"msconfig — avvio, servizi, esecuzione automatica",
   'su_regedit':"Editor del Registro", 'su_regedit_d':"regedit — modifica il Registro di Windows (attenzione!)",
   'su_gpedit':"Editor Criteri di gruppo", 'su_gpedit_d':"gpedit.msc — criteri locali (edizioni Pro)",
   'su_services':"Servizi", 'su_services_d':"services.msc — avvia/ferma i servizi di Windows",
   'su_startup':"Cartella Esecuzione automatica", 'su_startup_d':"shell:startup — app avviate all'accesso",
   'su_sys32':"Cartella System32", 'su_sys32_d':"Apri la directory System32 di Windows",
 },
 'pt': {
   'sys_machine':"Sistema", 'sys_battery':"Bateria", 'sys_battreport':"Relatório da bateria", 'sys_drives':"Discos",
   'sys_security':"Segurança", 'sys_summary':"Resumo", 'sys_advanced':"Avançado",
   'hide_fs':"Ocultar quando uma app entra em ecrã inteiro",
   'desc__t_classicmenu':"Alternar o menu de contexto estilo Windows 10",
   'cf_ctx_on':"Mudar para o menu de contexto clássico (Windows 10)? O Explorador reiniciará.",
   'cf_ctx_off':"Restaurar o menu de contexto do Windows 11? O Explorador reiniciará.",
   'tt_ctx_on':"Menu clássico ativado ✓", 'tt_ctx_off':"Menu do Windows 11 restaurado ✓",
   'su_sub':"Atalhos para painéis avançados e normalmente ocultos do Windows.",
   'su_god':"God Mode", 'su_god_d':"Todas as tarefas do Painel de Controlo numa lista",
   'su_dev':"Modo de programador", 'su_dev_d':"Abrir Definições → Para programadores",
   'su_msconfig':"Configuração do sistema", 'su_msconfig_d':"msconfig — arranque, serviços, iniciar",
   'su_regedit':"Editor de Registo", 'su_regedit_d':"regedit — editar o Registo do Windows (cuidado!)",
   'su_gpedit':"Editor de Políticas de Grupo", 'su_gpedit_d':"gpedit.msc — políticas locais (edições Pro)",
   'su_services':"Serviços", 'su_services_d':"services.msc — iniciar/parar serviços do Windows",
   'su_startup':"Pasta de arranque", 'su_startup_d':"shell:startup — apps que abrem ao iniciar sessão",
   'su_sys32':"Pasta System32", 'su_sys32_d':"Abrir o diretório System32 do Windows",
 },
 'ru': {
   'sys_machine':"Система", 'sys_battery':"Батарея", 'sys_battreport':"Отчёт о батарее", 'sys_drives':"Диски",
   'sys_security':"Безопасность", 'sys_summary':"Сводка", 'sys_advanced':"Подробно",
   'hide_fs':"Скрывать, когда приложение в полноэкранном режиме",
   'desc__t_classicmenu':"Переключить контекстное меню в стиле Windows 10",
   'cf_ctx_on':"Переключить на классическое меню (Windows 10)? Проводник перезапустится.",
   'cf_ctx_off':"Восстановить меню Windows 11? Проводник перезапустится.",
   'tt_ctx_on':"Классическое меню включено ✓", 'tt_ctx_off':"Меню Windows 11 восстановлено ✓",
   'su_sub':"Ярлыки к расширенным, обычно скрытым панелям Windows.",
   'su_god':"God Mode", 'su_god_d':"Все задачи Панели управления в одном списке",
   'su_dev':"Режим разработчика", 'su_dev_d':"Открыть Параметры → Для разработчиков",
   'su_msconfig':"Конфигурация системы", 'su_msconfig_d':"msconfig — загрузка, службы, автозагрузка",
   'su_regedit':"Редактор реестра", 'su_regedit_d':"regedit — редактирование реестра Windows (осторожно!)",
   'su_gpedit':"Редактор групповой политики", 'su_gpedit_d':"gpedit.msc — локальные политики (выпуски Pro)",
   'su_services':"Службы", 'su_services_d':"services.msc — запуск/остановка служб Windows",
   'su_startup':"Папка автозагрузки", 'su_startup_d':"shell:startup — приложения при входе",
   'su_sys32':"Папка System32", 'su_sys32_d':"Открыть каталог System32 Windows",
 },
}
for _lng, _d in NEW_V29_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# Expose the Superuser item descriptions as Tools-tab hover hints
# (the Tools tab looks up 'desc__<toolkey>').
for _lng in list(CUST_LABELS):
    for _k in ('su_god', 'su_dev', 'su_msconfig', 'su_regedit',
               'su_gpedit', 'su_services', 'su_startup', 'su_sys32'):
        _dv = CUST_LABELS[_lng].get(_k + '_d')
        if _dv:
            CUST_LABELS[_lng]['desc__' + _k] = _dv


for _lng, _v in {'en': 'Handy tools', 'el': 'Χρήσιμα εργαλεία', 'es': 'Utilidades', 'de': 'Praktische Tools', 'fr': 'Outils pratiques', 'it': 'Strumenti utili', 'pt': 'Ferramentas úteis', 'ru': 'Полезные инструменты'}.items():
    CUST_LABELS.setdefault(_lng, {})['cat_utils'] = _v


# Tools tab search / category chips / favorites (search placeholder
# 'tool_search' already exists in TOOL_I18N for all 8 languages)
for _lng, _d in {
 'en': {'tools_all': 'All', 'tools_favorites': 'Favorites',
        'tools_confirm_badge': 'confirmation',
        'tools_fav_empty': 'No favorites yet — tap the \u2605 on a tool to pin it here.'},
 'el': {'tools_all': 'Όλα', 'tools_favorites': 'Αγαπημένα',
        'tools_confirm_badge': 'επιβεβαίωση',
        'tools_fav_empty': 'Δεν έχεις αγαπημένα ακόμη — πάτα το \u2605 σε ένα εργαλείο για να το καρφιτσώσεις εδώ.'},
 'es': {'tools_all': 'Todo', 'tools_favorites': 'Favoritos',
        'tools_confirm_badge': 'confirmación',
        'tools_fav_empty': 'Aún no hay favoritos: toca la \u2605 de una herramienta para fijarla aquí.'},
 'de': {'tools_all': 'Alle', 'tools_favorites': 'Favoriten',
        'tools_confirm_badge': 'Bestätigung',
        'tools_fav_empty': 'Noch keine Favoriten — tippe auf den \u2605 eines Tools, um es hier anzuheften.'},
 'fr': {'tools_all': 'Tout', 'tools_favorites': 'Favoris',
        'tools_confirm_badge': 'confirmation',
        'tools_fav_empty': "Aucun favori pour le moment — touchez le \u2605 d'un outil pour l'épingler ici."},
 'it': {'tools_all': 'Tutti', 'tools_favorites': 'Preferiti',
        'tools_confirm_badge': 'conferma',
        'tools_fav_empty': 'Nessun preferito — tocca la \u2605 di uno strumento per fissarlo qui.'},
 'pt': {'tools_all': 'Tudo', 'tools_favorites': 'Favoritos',
        'tools_confirm_badge': 'confirmação',
        'tools_fav_empty': 'Ainda sem favoritos — toque na \u2605 de uma ferramenta para a fixar aqui.'},
 'ru': {'tools_all': 'Все', 'tools_favorites': 'Избранное',
        'tools_confirm_badge': 'подтверждение',
        'tools_fav_empty': 'Пока нет избранного — нажмите \u2605 у инструмента, чтобы закрепить его здесь.'},
}.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)


for _lng, _v in {'en': 'Performance alerts (CPU/RAM/battery)', 'el': 'Ειδοποιήσεις επιδόσεων (CPU/RAM/μπαταρία)', 'es': 'Alertas de rendimiento (CPU/RAM/batería)', 'de': 'Leistungswarnungen (CPU/RAM/Akku)', 'fr': 'Alertes de performance (CPU/RAM/batterie)', 'it': 'Avvisi prestazioni (CPU/RAM/batteria)', 'pt': 'Alertas de desempenho (CPU/RAM/bateria)', 'ru': 'Оповещения о нагрузке (ЦП/ОЗУ/батарея)'}.items():
    CUST_LABELS.setdefault(_lng, {})['perf_alerts'] = _v


for _lng, (_a, _b) in {'en': ('Free space per drive', 'Adds a small "C: 62%" cell to the bar for each drive you tick.'), 'el': ('Ελεύθερος χώρος ανά δίσκο', 'Προσθέτει ένα μικρό κελί «C: 62%» στη μπάρα για κάθε δίσκο που επιλέγεις.'), 'es': ('Espacio libre por unidad', 'Añade una pequeña celda «C: 62%» a la barra por cada unidad que marques.'), 'de': ('Freier Speicher je Laufwerk', 'Fügt der Leiste für jedes angehakte Laufwerk eine kleine "C: 62%"-Zelle hinzu.'), 'fr': ('Espace libre par disque', 'Ajoute une petite cellule « C: 62% » à la barre pour chaque disque coché.'), 'it': ('Spazio libero per disco', 'Aggiunge alla barra una piccola cella "C: 62%" per ogni disco selezionato.'), 'pt': ('Espaço livre por unidade', 'Adiciona à barra uma pequena célula "C: 62%" por cada unidade marcada.'), 'ru': ('Свободное место по дискам', 'Добавляет на панель небольшую ячейку «C: 62%» для каждого отмеченного диска.')}.items():
    CUST_LABELS.setdefault(_lng, {})['drive_space'] = _a
    CUST_LABELS.setdefault(_lng, {})['drive_space_hint'] = _b


for _lng, (_a, _b) in {'en': ('Diagnostics log', 'nothing logged'), 'el': ('Αρχείο διαγνωστικών', 'κανένα σφάλμα'), 'es': ('Registro de diagnóstico', 'sin registros'), 'de': ('Diagnoseprotokoll', 'nichts protokolliert'), 'fr': ('Journal de diagnostic', 'rien d’enregistré'), 'it': ('Registro diagnostico', 'nessuna voce'), 'pt': ('Registo de diagnóstico', 'nada registado'), 'ru': ('Журнал диагностики', 'записей нет')}.items():
    CUST_LABELS.setdefault(_lng, {})['diag_open'] = _a
    CUST_LABELS.setdefault(_lng, {})['diag_empty'] = _b


for _lng, (_a, _b) in {'en': ('no data', 'Hover a graph for the exact minute; during a spike it also names the process behind it.'), 'el': ('χωρίς δεδομένα', 'Πέρασε το ποντίκι πάνω από ένα γράφημα για το ακριβές λεπτό· σε αιχμή δείχνει και ποια διεργασία την προκάλεσε.'), 'es': ('sin datos', 'Pasa el ratón por un gráfico para ver el minuto exacto; en un pico también nombra el proceso que lo causó.'), 'de': ('keine Daten', 'Mit der Maus über ein Diagramm fahren für die genaue Minute; bei einer Spitze wird auch der verursachende Prozess genannt.'), 'fr': ('aucune donnée', 'Survolez un graphique pour la minute exacte ; lors d’un pic, il nomme aussi le processus responsable.'), 'it': ('nessun dato', 'Passa il mouse su un grafico per il minuto esatto; in un picco indica anche il processo che l’ha causato.'), 'pt': ('sem dados', 'Passe o rato sobre um gráfico para ver o minuto exato; num pico também indica o processo responsável.'), 'ru': ('нет данных', 'Наведите на график, чтобы увидеть точную минуту; во время пика он также покажет процесс-виновник.')}.items():
    CUST_LABELS.setdefault(_lng, {})['hist_nodata'] = _a
    CUST_LABELS.setdefault(_lng, {})['hist_hover'] = _b


SPEEDTEST_I18N = {'en': {'t_speedtest': 'Speed test', 'desc__t_speedtest': 'Measure your internet download, upload and latency.', 'st_sub': "Measures your connection against Cloudflare's network; nothing else is sent.", 'st_data': 'It uses up to about {mb} MB of data, which counts toward a metered plan.', 'st_cap_warn': "You've already used {pct}% of your monthly data limit.", 'st_ping': 'Ping', 'st_jitter': 'jitter', 'st_down': 'Download', 'st_up': 'Upload', 'st_start': 'Start test', 'st_cancel': 'Cancel', 'st_again': 'Run again', 'st_ph_ping': 'Measuring latency…', 'st_ph_down': 'Measuring download…', 'st_ph_up': 'Measuring upload…', 'st_done': 'Done: used {mb} MB of data.', 'st_err_busy': "Cloudflare's test server is limiting requests right now. Try again in a few minutes.", 'st_err_net': "Couldn't reach the test server. Check your connection.", 'st_cancelled': 'Cancelled.', 'st_recent': 'Recent results'}, 'el': {'t_speedtest': 'Τεστ ταχύτητας', 'desc__t_speedtest': 'Μέτρησε την ταχύτητα λήψης, αποστολής και την καθυστέρηση του internet σου.', 'st_sub': 'Μετράει τη σύνδεσή σου στο δίκτυο της Cloudflare· τίποτε άλλο δεν στέλνεται.', 'st_data': 'Χρησιμοποιεί έως περίπου {mb} MB δεδομένων, που μετράνε σε σύνδεση με όριο.', 'st_cap_warn': 'Έχεις ήδη χρησιμοποιήσει το {pct}% του μηνιαίου ορίου δεδομένων σου.', 'st_ping': 'Ping', 'st_jitter': 'jitter', 'st_down': 'Λήψη', 'st_up': 'Αποστολή', 'st_start': 'Έναρξη τεστ', 'st_cancel': 'Ακύρωση', 'st_again': 'Ξανά', 'st_ph_ping': 'Μέτρηση καθυστέρησης…', 'st_ph_down': 'Μέτρηση λήψης…', 'st_ph_up': 'Μέτρηση αποστολής…', 'st_done': 'Έτοιμο: χρησιμοποιήθηκαν {mb} MB δεδομένων.', 'st_err_busy': 'Ο server της Cloudflare περιορίζει τα αιτήματα αυτή τη στιγμή. Δοκίμασε ξανά σε λίγα λεπτά.', 'st_err_net': 'Δεν ήταν δυνατή η σύνδεση με τον server. Έλεγξε τη σύνδεσή σου.', 'st_cancelled': 'Ακυρώθηκε.', 'st_recent': 'Πρόσφατα αποτελέσματα'}, 'es': {'t_speedtest': 'Test de velocidad', 'desc__t_speedtest': 'Mide la descarga, la subida y la latencia de tu internet.', 'st_sub': 'Mide tu conexión contra la red de Cloudflare; no se envía nada más.', 'st_data': 'Usa hasta unos {mb} MB de datos, que cuentan en una tarifa limitada.', 'st_cap_warn': 'Ya has usado el {pct}% de tu límite mensual de datos.', 'st_ping': 'Ping', 'st_jitter': 'jitter', 'st_down': 'Descarga', 'st_up': 'Subida', 'st_start': 'Iniciar test', 'st_cancel': 'Cancelar', 'st_again': 'Repetir', 'st_ph_ping': 'Midiendo latencia…', 'st_ph_down': 'Midiendo descarga…', 'st_ph_up': 'Midiendo subida…', 'st_done': 'Listo: se usaron {mb} MB de datos.', 'st_err_busy': 'El servidor de Cloudflare está limitando las peticiones ahora. Inténtalo en unos minutos.', 'st_err_net': 'No se pudo contactar con el servidor. Revisa tu conexión.', 'st_cancelled': 'Cancelado.', 'st_recent': 'Resultados recientes'}, 'de': {'t_speedtest': 'Speedtest', 'desc__t_speedtest': 'Download, Upload und Latenz deiner Internetverbindung messen.', 'st_sub': 'Misst deine Verbindung gegen das Cloudflare-Netz; sonst wird nichts gesendet.', 'st_data': 'Verbraucht bis zu etwa {mb} MB Daten, die bei einem Volumentarif zählen.', 'st_cap_warn': 'Du hast bereits {pct}% deines monatlichen Datenlimits verbraucht.', 'st_ping': 'Ping', 'st_jitter': 'Jitter', 'st_down': 'Download', 'st_up': 'Upload', 'st_start': 'Test starten', 'st_cancel': 'Abbrechen', 'st_again': 'Erneut', 'st_ph_ping': 'Latenz wird gemessen…', 'st_ph_down': 'Download wird gemessen…', 'st_ph_up': 'Upload wird gemessen…', 'st_done': 'Fertig: {mb} MB Daten verbraucht.', 'st_err_busy': 'Der Cloudflare-Testserver begrenzt gerade Anfragen. Versuch es in ein paar Minuten erneut.', 'st_err_net': 'Testserver nicht erreichbar. Prüfe deine Verbindung.', 'st_cancelled': 'Abgebrochen.', 'st_recent': 'Letzte Ergebnisse'}, 'fr': {'t_speedtest': 'Test de débit', 'desc__t_speedtest': 'Mesurez le débit descendant, montant et la latence de votre connexion.', 'st_sub': 'Mesure votre connexion vers le réseau Cloudflare ; rien d’autre n’est envoyé.', 'st_data': 'Utilise jusqu’à environ {mb} Mo de données, comptés sur un forfait limité.', 'st_cap_warn': 'Vous avez déjà utilisé {pct}% de votre limite mensuelle de données.', 'st_ping': 'Ping', 'st_jitter': 'gigue', 'st_down': 'Descendant', 'st_up': 'Montant', 'st_start': 'Lancer le test', 'st_cancel': 'Annuler', 'st_again': 'Relancer', 'st_ph_ping': 'Mesure de la latence…', 'st_ph_down': 'Mesure du débit descendant…', 'st_ph_up': 'Mesure du débit montant…', 'st_done': 'Terminé : {mb} Mo de données utilisés.', 'st_err_busy': 'Le serveur de test de Cloudflare limite les requêtes pour l’instant. Réessayez dans quelques minutes.', 'st_err_net': 'Impossible de joindre le serveur de test. Vérifiez votre connexion.', 'st_cancelled': 'Annulé.', 'st_recent': 'Résultats récents'}, 'it': {'t_speedtest': 'Test di velocità', 'desc__t_speedtest': 'Misura download, upload e latenza della tua connessione.', 'st_sub': 'Misura la connessione verso la rete di Cloudflare; non viene inviato altro.', 'st_data': 'Usa fino a circa {mb} MB di dati, conteggiati su un piano a consumo.', 'st_cap_warn': 'Hai già usato il {pct}% del tuo limite dati mensile.', 'st_ping': 'Ping', 'st_jitter': 'jitter', 'st_down': 'Download', 'st_up': 'Upload', 'st_start': 'Avvia test', 'st_cancel': 'Annulla', 'st_again': 'Ripeti', 'st_ph_ping': 'Misura della latenza…', 'st_ph_down': 'Misura del download…', 'st_ph_up': 'Misura dell’upload…', 'st_done': 'Fatto: usati {mb} MB di dati.', 'st_err_busy': 'Il server di test di Cloudflare sta limitando le richieste. Riprova tra qualche minuto.', 'st_err_net': 'Impossibile raggiungere il server di test. Controlla la connessione.', 'st_cancelled': 'Annullato.', 'st_recent': 'Risultati recenti'}, 'pt': {'t_speedtest': 'Teste de velocidade', 'desc__t_speedtest': 'Meça o download, o upload e a latência da sua ligação.', 'st_sub': 'Mede a sua ligação contra a rede da Cloudflare; nada mais é enviado.', 'st_data': 'Usa até cerca de {mb} MB de dados, que contam num tarifário limitado.', 'st_cap_warn': 'Já usou {pct}% do seu limite mensal de dados.', 'st_ping': 'Ping', 'st_jitter': 'jitter', 'st_down': 'Download', 'st_up': 'Upload', 'st_start': 'Iniciar teste', 'st_cancel': 'Cancelar', 'st_again': 'Repetir', 'st_ph_ping': 'A medir a latência…', 'st_ph_down': 'A medir o download…', 'st_ph_up': 'A medir o upload…', 'st_done': 'Concluído: foram usados {mb} MB de dados.', 'st_err_busy': 'O servidor de teste da Cloudflare está a limitar pedidos. Tente de novo dentro de alguns minutos.', 'st_err_net': 'Não foi possível contactar o servidor de teste. Verifique a ligação.', 'st_cancelled': 'Cancelado.', 'st_recent': 'Resultados recentes'}, 'ru': {'t_speedtest': 'Тест скорости', 'desc__t_speedtest': 'Измерьте скорость загрузки, отдачи и задержку вашего интернета.', 'st_sub': 'Измеряет подключение к сети Cloudflare; больше ничего не отправляется.', 'st_data': 'Расходует примерно до {mb} МБ трафика, что учитывается на лимитном тарифе.', 'st_cap_warn': 'Вы уже израсходовали {pct}% месячного лимита трафика.', 'st_ping': 'Пинг', 'st_jitter': 'джиттер', 'st_down': 'Загрузка', 'st_up': 'Отдача', 'st_start': 'Начать тест', 'st_cancel': 'Отмена', 'st_again': 'Повторить', 'st_ph_ping': 'Измерение задержки…', 'st_ph_down': 'Измерение загрузки…', 'st_ph_up': 'Измерение отдачи…', 'st_done': 'Готово: израсходовано {mb} МБ трафика.', 'st_err_busy': 'Сервер Cloudflare сейчас ограничивает запросы. Попробуйте через несколько минут.', 'st_err_net': 'Не удалось связаться с сервером теста. Проверьте подключение.', 'st_cancelled': 'Отменено.', 'st_recent': 'Последние результаты'}}
for _lng, _d in SPEEDTEST_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Color picker / Always on top / Bulk rename labels (v2.13) ─────────
TOOLS213_I18N = {
 'en':{'t_colorpicker':'Colour picker','desc__t_colorpicker':'Magnify any pixel on screen and copy its colour as HEX. Click to copy, Esc to cancel.',
       't_alwaysontop':'Always on top','desc__t_alwaysontop':'Pin the window you are using above all others. Press again to unpin.',
       't_rename':'Bulk rename','desc__t_rename':'Rename many files at once with find & replace or a regular expression, with a preview before anything changes.',
       'cp_copied':'copied','cp_hint':'Click to copy · Esc to cancel',
       'aot_pinned':'Pinned on top','aot_unpinned':'No longer on top',
       'aot_denied':'That window cannot be pinned (it runs as administrator)',
       'hk_lbl':'Global hotkeys','hk_hint':'Shortcuts that work anywhere in Windows. Turn off if they clash with another app.',
       'hk_taken':'in use by another app',
       'rn_title':'Bulk rename','rn_folder':'Folder','rn_choose':'Choose folder…',
       'rn_find':'Find','rn_replace':'Replace with','rn_regex':'Regular expression',
       'rn_case':'Match case','rn_ext':'Include file extension',
       'rn_apply':'Rename','rn_confirm':'Rename {n} file(s)?','rn_done':'{n} file(s) renamed',
       'rn_nofiles':'No files in this folder.','rn_invalid':'invalid name','rn_dup':'name already used',
       'rn_changed':'{n} of {t} will change','rn_nothing':'Nothing to rename yet — type something to find.'},
 'el':{'t_colorpicker':'Επιλογή χρώματος','desc__t_colorpicker':'Μεγέθυνε οποιοδήποτε pixel της οθόνης και αντίγραψε το χρώμα του σε HEX. Κλικ για αντιγραφή, Esc για ακύρωση.',
       't_alwaysontop':'Πάντα επάνω','desc__t_alwaysontop':'Καρφίτσωσε το παράθυρο που χρησιμοποιείς πάνω από όλα. Πάτησε ξανά για ξεκαρφίτσωμα.',
       't_rename':'Μαζική μετονομασία','desc__t_rename':'Μετονόμασε πολλά αρχεία μαζί με εύρεση & αντικατάσταση ή κανονική έκφραση, με προεπισκόπηση πριν αλλάξει οτιδήποτε.',
       'cp_copied':'αντιγράφηκε','cp_hint':'Κλικ για αντιγραφή · Esc για ακύρωση',
       'aot_pinned':'Καρφιτσώθηκε επάνω','aot_unpinned':'Δεν είναι πια επάνω',
       'aot_denied':'Αυτό το παράθυρο δεν καρφιτσώνεται (τρέχει ως διαχειριστής)',
       'hk_lbl':'Καθολικές συντομεύσεις','hk_hint':'Συντομεύσεις που δουλεύουν παντού στα Windows. Κλείσ’ τες αν συγκρούονται με άλλη εφαρμογή.',
       'hk_taken':'σε χρήση από άλλη εφαρμογή',
       'rn_title':'Μαζική μετονομασία','rn_folder':'Φάκελος','rn_choose':'Επιλογή φακέλου…',
       'rn_find':'Εύρεση','rn_replace':'Αντικατάσταση με','rn_regex':'Κανονική έκφραση',
       'rn_case':'Διάκριση πεζών/κεφαλαίων','rn_ext':'Να περιλαμβάνεται η κατάληξη',
       'rn_apply':'Μετονομασία','rn_confirm':'Μετονομασία {n} αρχείων;','rn_done':'Μετονομάστηκαν {n} αρχεία',
       'rn_nofiles':'Δεν υπάρχουν αρχεία σε αυτόν τον φάκελο.','rn_invalid':'μη έγκυρο όνομα','rn_dup':'το όνομα χρησιμοποιείται ήδη',
       'rn_changed':'{n} από {t} θα αλλάξουν','rn_nothing':'Τίποτα προς μετονομασία ακόμα — γράψε κάτι στην εύρεση.'},
 'es':{'t_colorpicker':'Selector de color','desc__t_colorpicker':'Amplía cualquier píxel de la pantalla y copia su color en HEX. Clic para copiar, Esc para cancelar.',
       't_alwaysontop':'Siempre visible','desc__t_alwaysontop':'Fija la ventana que estás usando por encima de las demás. Púlsalo otra vez para soltarla.',
       't_rename':'Renombrado masivo','desc__t_rename':'Renombra muchos archivos a la vez con buscar y reemplazar o una expresión regular, con vista previa antes de cambiar nada.',
       'cp_copied':'copiado','cp_hint':'Clic para copiar · Esc para cancelar',
       'aot_pinned':'Fijada encima','aot_unpinned':'Ya no está encima',
       'aot_denied':'Esa ventana no se puede fijar (se ejecuta como administrador)',
       'hk_lbl':'Atajos globales','hk_hint':'Atajos que funcionan en todo Windows. Desactívalos si chocan con otra aplicación.',
       'hk_taken':'en uso por otra aplicación',
       'rn_title':'Renombrado masivo','rn_folder':'Carpeta','rn_choose':'Elegir carpeta…',
       'rn_find':'Buscar','rn_replace':'Reemplazar por','rn_regex':'Expresión regular',
       'rn_case':'Distinguir mayúsculas','rn_ext':'Incluir la extensión',
       'rn_apply':'Renombrar','rn_confirm':'¿Renombrar {n} archivo(s)?','rn_done':'{n} archivo(s) renombrados',
       'rn_nofiles':'No hay archivos en esta carpeta.','rn_invalid':'nombre no válido','rn_dup':'nombre ya usado',
       'rn_changed':'{n} de {t} cambiarán','rn_nothing':'Nada que renombrar todavía: escribe algo en Buscar.'},
 'de':{'t_colorpicker':'Farbwähler','desc__t_colorpicker':'Beliebiges Pixel auf dem Bildschirm vergrößern und die Farbe als HEX kopieren. Klick zum Kopieren, Esc zum Abbrechen.',
       't_alwaysontop':'Immer im Vordergrund','desc__t_alwaysontop':'Heftet das gerade benutzte Fenster über alle anderen. Nochmal drücken zum Lösen.',
       't_rename':'Sammel-Umbenennen','desc__t_rename':'Viele Dateien auf einmal umbenennen – per Suchen & Ersetzen oder regulärem Ausdruck, mit Vorschau bevor sich etwas ändert.',
       'cp_copied':'kopiert','cp_hint':'Klick zum Kopieren · Esc zum Abbrechen',
       'aot_pinned':'Im Vordergrund fixiert','aot_unpinned':'Nicht mehr im Vordergrund',
       'aot_denied':'Dieses Fenster lässt sich nicht fixieren (läuft als Administrator)',
       'hk_lbl':'Globale Tastenkürzel','hk_hint':'Kürzel, die überall in Windows funktionieren. Abschalten, wenn sie mit einer anderen App kollidieren.',
       'hk_taken':'von einer anderen App belegt',
       'rn_title':'Sammel-Umbenennen','rn_folder':'Ordner','rn_choose':'Ordner wählen…',
       'rn_find':'Suchen','rn_replace':'Ersetzen durch','rn_regex':'Regulärer Ausdruck',
       'rn_case':'Groß-/Kleinschreibung beachten','rn_ext':'Dateiendung einbeziehen',
       'rn_apply':'Umbenennen','rn_confirm':'{n} Datei(en) umbenennen?','rn_done':'{n} Datei(en) umbenannt',
       'rn_nofiles':'Keine Dateien in diesem Ordner.','rn_invalid':'ungültiger Name','rn_dup':'Name bereits vergeben',
       'rn_changed':'{n} von {t} werden geändert','rn_nothing':'Noch nichts umzubenennen – gib etwas zum Suchen ein.'},
 'fr':{'t_colorpicker':'Pipette à couleurs','desc__t_colorpicker':'Agrandissez n’importe quel pixel de l’écran et copiez sa couleur en HEX. Clic pour copier, Échap pour annuler.',
       't_alwaysontop':'Toujours au premier plan','desc__t_alwaysontop':'Épingle la fenêtre utilisée au-dessus de toutes les autres. Appuyez de nouveau pour la détacher.',
       't_rename':'Renommage par lot','desc__t_rename':'Renommez plusieurs fichiers d’un coup avec rechercher-remplacer ou une expression régulière, avec aperçu avant toute modification.',
       'cp_copied':'copié','cp_hint':'Clic pour copier · Échap pour annuler',
       'aot_pinned':'Épinglée au premier plan','aot_unpinned':'N’est plus au premier plan',
       'aot_denied':'Cette fenêtre ne peut pas être épinglée (elle s’exécute en administrateur)',
       'hk_lbl':'Raccourcis globaux','hk_hint':'Raccourcis actifs partout dans Windows. Désactivez-les s’ils entrent en conflit avec une autre application.',
       'hk_taken':'déjà utilisé par une autre application',
       'rn_title':'Renommage par lot','rn_folder':'Dossier','rn_choose':'Choisir un dossier…',
       'rn_find':'Rechercher','rn_replace':'Remplacer par','rn_regex':'Expression régulière',
       'rn_case':'Respecter la casse','rn_ext':'Inclure l’extension',
       'rn_apply':'Renommer','rn_confirm':'Renommer {n} fichier(s) ?','rn_done':'{n} fichier(s) renommé(s)',
       'rn_nofiles':'Aucun fichier dans ce dossier.','rn_invalid':'nom non valide','rn_dup':'nom déjà utilisé',
       'rn_changed':'{n} sur {t} seront modifiés','rn_nothing':'Rien à renommer pour l’instant — saisissez un texte à rechercher.'},
 'it':{'t_colorpicker':'Selettore colore','desc__t_colorpicker':'Ingrandisci qualsiasi pixel sullo schermo e copia il suo colore in HEX. Clic per copiare, Esc per annullare.',
       't_alwaysontop':'Sempre in primo piano','desc__t_alwaysontop':'Fissa la finestra che stai usando sopra tutte le altre. Premi di nuovo per sbloccarla.',
       't_rename':'Rinomina in blocco','desc__t_rename':'Rinomina molti file insieme con trova e sostituisci o un’espressione regolare, con anteprima prima di cambiare qualcosa.',
       'cp_copied':'copiato','cp_hint':'Clic per copiare · Esc per annullare',
       'aot_pinned':'Fissata in primo piano','aot_unpinned':'Non più in primo piano',
       'aot_denied':'Questa finestra non può essere fissata (è in esecuzione come amministratore)',
       'hk_lbl':'Scorciatoie globali','hk_hint':'Scorciatoie che funzionano ovunque in Windows. Disattivale se vanno in conflitto con un’altra app.',
       'hk_taken':'già usata da un’altra app',
       'rn_title':'Rinomina in blocco','rn_folder':'Cartella','rn_choose':'Scegli cartella…',
       'rn_find':'Trova','rn_replace':'Sostituisci con','rn_regex':'Espressione regolare',
       'rn_case':'Maiuscole/minuscole','rn_ext':'Includi l’estensione',
       'rn_apply':'Rinomina','rn_confirm':'Rinominare {n} file?','rn_done':'{n} file rinominati',
       'rn_nofiles':'Nessun file in questa cartella.','rn_invalid':'nome non valido','rn_dup':'nome già usato',
       'rn_changed':'{n} su {t} verranno modificati','rn_nothing':'Niente da rinominare — scrivi qualcosa da cercare.'},
 'pt':{'t_colorpicker':'Selecionador de cor','desc__t_colorpicker':'Amplie qualquer pixel do ecrã e copie a sua cor em HEX. Clique para copiar, Esc para cancelar.',
       't_alwaysontop':'Sempre visível','desc__t_alwaysontop':'Fixa a janela que está a usar por cima de todas as outras. Prima novamente para soltar.',
       't_rename':'Renomear em massa','desc__t_rename':'Renomeie muitos ficheiros de uma vez com localizar e substituir ou uma expressão regular, com pré-visualização antes de mudar seja o que for.',
       'cp_copied':'copiado','cp_hint':'Clique para copiar · Esc para cancelar',
       'aot_pinned':'Fixada por cima','aot_unpinned':'Já não está por cima',
       'aot_denied':'Essa janela não pode ser fixada (corre como administrador)',
       'hk_lbl':'Atalhos globais','hk_hint':'Atalhos que funcionam em todo o Windows. Desligue se entrarem em conflito com outra aplicação.',
       'hk_taken':'em uso por outra aplicação',
       'rn_title':'Renomear em massa','rn_folder':'Pasta','rn_choose':'Escolher pasta…',
       'rn_find':'Localizar','rn_replace':'Substituir por','rn_regex':'Expressão regular',
       'rn_case':'Diferenciar maiúsculas','rn_ext':'Incluir a extensão',
       'rn_apply':'Renomear','rn_confirm':'Renomear {n} ficheiro(s)?','rn_done':'{n} ficheiro(s) renomeados',
       'rn_nofiles':'Não há ficheiros nesta pasta.','rn_invalid':'nome inválido','rn_dup':'nome já utilizado',
       'rn_changed':'{n} de {t} vão mudar','rn_nothing':'Nada para renomear ainda — escreva algo em Localizar.'},
 'ru':{'t_colorpicker':'Пипетка','desc__t_colorpicker':'Увеличьте любой пиксель на экране и скопируйте его цвет в HEX. Клик — скопировать, Esc — отмена.',
       't_alwaysontop':'Поверх всех окон','desc__t_alwaysontop':'Закрепляет текущее окно поверх остальных. Нажмите ещё раз, чтобы открепить.',
       't_rename':'Массовое переименование','desc__t_rename':'Переименуйте много файлов сразу — поиском и заменой или регулярным выражением, с предпросмотром до внесения изменений.',
       'cp_copied':'скопировано','cp_hint':'Клик — скопировать · Esc — отмена',
       'aot_pinned':'Закреплено поверх','aot_unpinned':'Больше не поверх всех',
       'aot_denied':'Это окно нельзя закрепить (запущено от администратора)',
       'hk_lbl':'Глобальные сочетания','hk_hint':'Сочетания клавиш работают везде в Windows. Отключите, если конфликтуют с другим приложением.',
       'hk_taken':'занято другим приложением',
       'rn_title':'Массовое переименование','rn_folder':'Папка','rn_choose':'Выбрать папку…',
       'rn_find':'Найти','rn_replace':'Заменить на','rn_regex':'Регулярное выражение',
       'rn_case':'Учитывать регистр','rn_ext':'Включая расширение',
       'rn_apply':'Переименовать','rn_confirm':'Переименовать {n} файл(ов)?','rn_done':'Переименовано файлов: {n}',
       'rn_nofiles':'В этой папке нет файлов.','rn_invalid':'недопустимое имя','rn_dup':'имя уже занято',
       'rn_changed':'Изменится {n} из {t}','rn_nothing':'Пока нечего переименовывать — введите текст для поиска.'},
}
for _lng, _d in TOOLS213_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)


# ── PowerToys-inspired tools (v2.10): Keep Awake, Light Switch, Env Vars ──
POWERTOOLS_I18N = {
 'en':{'t_awake':'Keep awake','desc__t_awake':'Prevent sleep & screen-off while enabled (click again to turn off)',
       'tt_awake_on':"☕ Keep awake ON — the PC won't sleep",
       'tt_awake_off':'Keep awake off — normal power settings',
       't_lightswitch':'Dark / light mode','desc__t_lightswitch':'Toggle the Windows dark & light theme',
       'tt_theme_light':'☀ Light mode ✓','tt_theme_dark':'🌙 Dark mode ✓',
       'su_envvars':'Environment Variables','desc__su_envvars':'Edit user & system environment variables'},
 'el':{'t_awake':'Keep awake (χωρίς ύπνο)','desc__t_awake':'Αποτρέπει ύπνο & σβήσιμο οθόνης όσο είναι ενεργό (ξαναπάτησέ το για απενεργοποίηση)',
       'tt_awake_on':'☕ Keep awake ενεργό — το PC δεν θα κοιμηθεί',
       'tt_awake_off':'Keep awake ανενεργό — κανονική εξοικονόμηση',
       't_lightswitch':'Σκούρο / ανοιχτό θέμα','desc__t_lightswitch':'Εναλλαγή σκούρου & ανοιχτού θέματος των Windows',
       'tt_theme_light':'☀ Ανοιχτό θέμα ✓','tt_theme_dark':'🌙 Σκούρο θέμα ✓',
       'su_envvars':'Μεταβλητές περιβάλλοντος','desc__su_envvars':'Επεξεργασία μεταβλητών περιβάλλοντος χρήστη & συστήματος'},
 'es':{'t_awake':'Mantener despierto','desc__t_awake':'Evita la suspensión y el apagado de pantalla mientras está activo',
       'tt_awake_on':'☕ Activado — el PC no se suspenderá',
       'tt_awake_off':'Desactivado — energía normal',
       't_lightswitch':'Modo oscuro / claro','desc__t_lightswitch':'Alternar el tema oscuro y claro de Windows',
       'tt_theme_light':'☀ Modo claro ✓','tt_theme_dark':'🌙 Modo oscuro ✓',
       'su_envvars':'Variables de entorno','desc__su_envvars':'Editar variables de entorno de usuario y sistema'},
 'de':{'t_awake':'Wach halten','desc__t_awake':'Verhindert Standby & Bildschirm-Aus, solange aktiv',
       'tt_awake_on':'☕ Aktiv — der PC schläft nicht ein',
       'tt_awake_off':'Aus — normale Energieeinstellungen',
       't_lightswitch':'Dunkel-/Hellmodus','desc__t_lightswitch':'Windows-Design zwischen Dunkel und Hell umschalten',
       'tt_theme_light':'☀ Heller Modus ✓','tt_theme_dark':'🌙 Dunkler Modus ✓',
       'su_envvars':'Umgebungsvariablen','desc__su_envvars':'Benutzer- & Systemumgebungsvariablen bearbeiten'},
 'fr':{'t_awake':'Garder éveillé','desc__t_awake':"Empêche la veille et l'extinction de l'écran tant qu'actif",
       'tt_awake_on':'☕ Actif — le PC ne se mettra pas en veille',
       'tt_awake_off':'Désactivé — alimentation normale',
       't_lightswitch':'Mode sombre / clair','desc__t_lightswitch':'Basculer le thème Windows sombre / clair',
       'tt_theme_light':'☀ Mode clair ✓','tt_theme_dark':'🌙 Mode sombre ✓',
       'su_envvars':"Variables d'environnement",'desc__su_envvars':"Modifier les variables d'environnement utilisateur et système"},
 'it':{'t_awake':'Mantieni attivo','desc__t_awake':'Impedisce sospensione e spegnimento schermo finché attivo',
       'tt_awake_on':'☕ Attivo — il PC non andrà in sospensione',
       'tt_awake_off':'Disattivato — alimentazione normale',
       't_lightswitch':'Tema scuro / chiaro','desc__t_lightswitch':'Alterna il tema scuro e chiaro di Windows',
       'tt_theme_light':'☀ Tema chiaro ✓','tt_theme_dark':'🌙 Tema scuro ✓',
       'su_envvars':"Variabili d'ambiente",'desc__su_envvars':"Modifica le variabili d'ambiente utente e di sistema"},
 'pt':{'t_awake':'Manter acordado','desc__t_awake':'Impede a suspensão e o desligar do ecrã enquanto ativo',
       'tt_awake_on':'☕ Ativo — o PC não vai dormir',
       'tt_awake_off':'Desativado — energia normal',
       't_lightswitch':'Modo escuro / claro','desc__t_lightswitch':'Alternar o tema escuro e claro do Windows',
       'tt_theme_light':'☀ Modo claro ✓','tt_theme_dark':'🌙 Modo escuro ✓',
       'su_envvars':'Variáveis de ambiente','desc__su_envvars':'Editar variáveis de ambiente do utilizador e do sistema'},
 'ru':{'t_awake':'Не засыпать','desc__t_awake':'Пока включено, ПК не уходит в сон и экран не гаснет',
       'tt_awake_on':'☕ Включено — ПК не уснёт',
       'tt_awake_off':'Выключено — обычное энергосбережение',
       't_lightswitch':'Тёмная / светлая тема','desc__t_lightswitch':'Переключить тёмную и светлую тему Windows',
       'tt_theme_light':'☀ Светлая тема ✓','tt_theme_dark':'🌙 Тёмная тема ✓',
       'su_envvars':'Переменные среды','desc__su_envvars':'Изменить переменные среды пользователя и системы'},
}
for _lng, _d in POWERTOOLS_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# ── Disk usage / Battery health / Wi-Fi / Connection labels (v2.15) ───
V215_I18N = {
 'en': {
  't_diskusage': "What's filling the disk?",
  'desc__t_diskusage': 'See which folders and files take up the most space. Nothing is deleted.',
  't_batthealth': 'Battery health',
  'desc__t_batthealth': "How much of its original capacity your battery still holds, and how that changed over time.",
  'du_sub': 'Pick a drive or folder. Click a folder to look inside, ↗ opens it in File Explorer. PulseDeck never deletes anything here.',
  'du_pick': 'Pick a drive or folder to scan.',
  'du_folder': 'Folder…',
  'du_scanning': 'Scanning… {n} files · {size}',
  'du_done': '{size} in {n} files · scanned in {s} s',
  'du_cloud': '{size} more is online-only (OneDrive) and takes no space here.',
  'du_skipped': "{n} folders couldn't be read (Windows keeps them private).",
  'du_up': 'Up',
  'du_files_here': 'Files in this folder',
  'du_folders': 'Folders',
  'du_largest': 'Largest files',
  'bh_sub': "Read from Windows' own battery report. No admin rights needed.",
  'bh_loading': 'Reading the battery report…',
  'bh_err': "Windows couldn't produce a battery report.",
  'bh_none': 'No battery found.',
  'bh_health': 'Health',
  'bh_good': 'Good',
  'bh_fair': 'Fair: noticeably worn',
  'bh_poor': 'Worn: a replacement is worth considering',
  'bh_design': 'Design capacity',
  'bh_full': 'Full charge capacity',
  'bh_wear': 'Wear',
  'bh_cycles': 'Charge cycles',
  'bh_model': 'Battery',
  'bh_history': 'Capacity over time',
  'bh_report': 'Save the full Windows battery report',
  'wf_ssid': 'Network',
  'wf_band': 'Band',
  'wf_channel': 'channel',
  'wf_standard': 'Standard',
  'wf_link': 'Link speed',
  'wf_hidden': 'Network name hidden: allow location for desktop apps to show it',
  'wf_none': 'Not connected to Wi-Fi',
  'cn_title': 'Connection',
  'cn_monitor': 'Monitor the connection (packet loss and outages)',
  'cn_hint': 'Sends a tiny ping to 1.1.1.1 every 3 seconds (8.8.8.8 if that one doesn\'t answer), about 2 MB a day. Results stay on this PC.',
  'cn_notice_title': 'Connection monitoring',
  'cn_notice_sub': 'PulseDeck · first launch',
  'cn_notice_body': 'PulseDeck sends a tiny ping to 1.1.1.1 every 3 seconds to measure latency, packet loss and outages. About 2 MB a day — results stay only on this PC.',
  'cn_notice_live': 'Live:',
  'cn_notice_loss': 'loss {p}%',
  'cn_notice_keep': 'Keep it on',
  'cn_notice_off': 'Turn it off',
  'cn_notice_note': 'Change anytime: Settings → History → Connection',
  'cn_collect': 'Collecting: the first minutes appear shortly.',
  'cn_ping_avg': 'avg ping',
  'cn_loss': 'packet loss',
  'cn_loss5': 'Packet loss (5 min)',
  'cn_jitter': 'jitter',
  'cn_outages': '{n} outages',
  'cn_recent': 'Recent outages',
  'cn_ongoing': 'ongoing',
  'cn_offline': 'Offline',
  'cn_since': 'since {t}',
  'cn_cause_net': 'Internet down',
  'cn_cause_local': 'Network disconnected',
  'cn_min': '{m} min',
  'cn_sec': '{s} s',
 },
 'el': {
  't_diskusage': 'Τι γεμίζει τον δίσκο;',
  'desc__t_diskusage': 'Δες ποιοι φάκελοι και ποια αρχεία πιάνουν τον περισσότερο χώρο. Δεν σβήνεται τίποτα.',
  't_batthealth': 'Υγεία μπαταρίας',
  'desc__t_batthealth': 'Πόση από την αρχική της χωρητικότητα κρατάει ακόμα η μπαταρία σου, και πώς άλλαξε με τον καιρό.',
  'du_sub': 'Διάλεξε δίσκο ή φάκελο. Κλικ σε φάκελο για να δεις μέσα του, το ↗ τον ανοίγει στην Εξερεύνηση αρχείων. Το PulseDeck δεν σβήνει τίποτα εδώ.',
  'du_pick': 'Διάλεξε δίσκο ή φάκελο για σάρωση.',
  'du_folder': 'Φάκελος…',
  'du_scanning': 'Σάρωση… {n} αρχεία · {size}',
  'du_done': '{size} σε {n} αρχεία · σάρωση σε {s} δ',
  'du_cloud': 'Άλλα {size} είναι μόνο online (OneDrive) και δεν πιάνουν χώρο εδώ.',
  'du_skipped': '{n} φάκελοι δεν διαβάστηκαν (τους κρατάνε ιδιωτικούς τα Windows).',
  'du_up': 'Πάνω',
  'du_files_here': 'Αρχεία σε αυτόν τον φάκελο',
  'du_folders': 'Φάκελοι',
  'du_largest': 'Μεγαλύτερα αρχεία',
  'bh_sub': 'Από την αναφορά μπαταρίας των ίδιων των Windows. Χωρίς δικαιώματα διαχειριστή.',
  'bh_loading': 'Ανάγνωση της αναφοράς μπαταρίας…',
  'bh_err': 'Τα Windows δεν μπόρεσαν να βγάλουν αναφορά μπαταρίας.',
  'bh_none': 'Δεν βρέθηκε μπαταρία.',
  'bh_health': 'Υγεία',
  'bh_good': 'Καλή',
  'bh_fair': 'Μέτρια: έχει φθαρεί αισθητά',
  'bh_poor': 'Φθαρμένη: αξίζει να σκεφτείς αντικατάσταση',
  'bh_design': 'Χωρητικότητα εργοστασίου',
  'bh_full': 'Χωρητικότητα πλήρους φόρτισης',
  'bh_wear': 'Φθορά',
  'bh_cycles': 'Κύκλοι φόρτισης',
  'bh_model': 'Μπαταρία',
  'bh_history': 'Χωρητικότητα με τον καιρό',
  'bh_report': 'Αποθήκευση πλήρους αναφοράς μπαταρίας των Windows',
  'wf_ssid': 'Δίκτυο',
  'wf_band': 'Ζώνη',
  'wf_channel': 'κανάλι',
  'wf_standard': 'Πρότυπο',
  'wf_link': 'Ταχύτητα σύνδεσης',
  'wf_hidden': 'Το όνομα δικτύου κρύβεται: επίτρεψε την τοποθεσία για εφαρμογές desktop',
  'wf_none': 'Δεν υπάρχει σύνδεση Wi-Fi',
  'cn_title': 'Σύνδεση',
  'cn_monitor': 'Παρακολούθηση σύνδεσης (απώλεια πακέτων και διακοπές)',
  'cn_hint': 'Στέλνει ένα μικροσκοπικό ping στο 1.1.1.1 κάθε 3 δευτερόλεπτα (στο 8.8.8.8 αν εκείνο δεν απαντά), περίπου 2 MB τη μέρα. Τα αποτελέσματα μένουν σε αυτό το PC.',
  'cn_notice_title': 'Παρακολούθηση σύνδεσης',
  'cn_notice_sub': 'PulseDeck · πρώτη εκκίνηση',
  'cn_notice_body': 'Το PulseDeck στέλνει ένα μικροσκοπικό ping στο 1.1.1.1 κάθε 3 δευτερόλεπτα για να μετράει καθυστέρηση, απώλεια πακέτων και διακοπές. Περίπου 2 MB τη μέρα — τα αποτελέσματα μένουν μόνο σε αυτό το PC.',
  'cn_notice_live': 'Ζωντανά:',
  'cn_notice_loss': 'απώλεια {p}%',
  'cn_notice_keep': 'Κράτα το ανοιχτό',
  'cn_notice_off': 'Κλείσ’ το',
  'cn_notice_note': 'Αλλάζει όποτε θες: Ρυθμίσεις → Ιστορικό → Σύνδεση',
  'cn_collect': 'Συλλογή δεδομένων: τα πρώτα λεπτά εμφανίζονται σύντομα.',
  'cn_ping_avg': 'μέσο ping',
  'cn_loss': 'απώλεια πακέτων',
  'cn_loss5': 'Απώλεια πακέτων (5 λεπτά)',
  'cn_jitter': 'jitter',
  'cn_outages': '{n} διακοπές',
  'cn_recent': 'Πρόσφατες διακοπές',
  'cn_ongoing': 'σε εξέλιξη',
  'cn_offline': 'Χωρίς σύνδεση',
  'cn_since': 'από τις {t}',
  'cn_cause_net': 'Έπεσε το internet',
  'cn_cause_local': 'Αποσυνδέθηκε το δίκτυο',
  'cn_min': '{m} λεπτά',
  'cn_sec': '{s} δ',
 },
 'es': {
  't_diskusage': '¿Qué está llenando el disco?',
  'desc__t_diskusage': 'Mira qué carpetas y archivos ocupan más espacio. No se borra nada.',
  't_batthealth': 'Salud de la batería',
  'desc__t_batthealth': 'Cuánta de su capacidad original conserva tu batería y cómo ha cambiado con el tiempo.',
  'du_sub': 'Elige una unidad o carpeta. Haz clic en una carpeta para ver su interior; ↗ la abre en el Explorador. PulseDeck nunca borra nada aquí.',
  'du_pick': 'Elige una unidad o carpeta para analizar.',
  'du_folder': 'Carpeta…',
  'du_scanning': 'Analizando… {n} archivos · {size}',
  'du_done': '{size} en {n} archivos · analizado en {s} s',
  'du_cloud': 'Otros {size} solo están en línea (OneDrive) y no ocupan espacio aquí.',
  'du_skipped': 'No se pudieron leer {n} carpetas (Windows las mantiene privadas).',
  'du_up': 'Subir',
  'du_files_here': 'Archivos de esta carpeta',
  'du_folders': 'Carpetas',
  'du_largest': 'Archivos más grandes',
  'bh_sub': 'Leído del propio informe de batería de Windows. No requiere permisos de administrador.',
  'bh_loading': 'Leyendo el informe de batería…',
  'bh_err': 'Windows no pudo generar un informe de batería.',
  'bh_none': 'No se encontró ninguna batería.',
  'bh_health': 'Salud',
  'bh_good': 'Buena',
  'bh_fair': 'Regular: bastante desgastada',
  'bh_poor': 'Desgastada: conviene pensar en cambiarla',
  'bh_design': 'Capacidad de diseño',
  'bh_full': 'Capacidad de carga completa',
  'bh_wear': 'Desgaste',
  'bh_cycles': 'Ciclos de carga',
  'bh_model': 'Batería',
  'bh_history': 'Capacidad a lo largo del tiempo',
  'bh_report': 'Guardar el informe completo de batería de Windows',
  'wf_ssid': 'Red',
  'wf_band': 'Banda',
  'wf_channel': 'canal',
  'wf_standard': 'Estándar',
  'wf_link': 'Velocidad de enlace',
  'wf_hidden': 'Nombre de red oculto: permite la ubicación a las apps de escritorio para verlo',
  'wf_none': 'Sin conexión Wi-Fi',
  'cn_title': 'Conexión',
  'cn_monitor': 'Vigilar la conexión (pérdida de paquetes y cortes)',
  'cn_hint': 'Envía un ping diminuto a 1.1.1.1 cada 3 segundos (a 8.8.8.8 si ese no responde), unos 2 MB al día. Los resultados se quedan en este PC.',
  'cn_notice_title': 'Supervisión de la conexión',
  'cn_notice_sub': 'PulseDeck · primer inicio',
  'cn_notice_body': 'PulseDeck envía un ping diminuto a 1.1.1.1 cada 3 segundos para medir la latencia, la pérdida de paquetes y los cortes. Unos 2 MB al día: los resultados se quedan solo en este PC.',
  'cn_notice_live': 'En directo:',
  'cn_notice_loss': 'pérdida {p}%',
  'cn_notice_keep': 'Déjalo activado',
  'cn_notice_off': 'Desactívalo',
  'cn_notice_note': 'Cámbialo cuando quieras: Ajustes → Historial → Conexión',
  'cn_collect': 'Recopilando: los primeros minutos aparecerán en breve.',
  'cn_ping_avg': 'ping medio',
  'cn_loss': 'pérdida de paquetes',
  'cn_loss5': 'Pérdida de paquetes (5 min)',
  'cn_jitter': 'jitter',
  'cn_outages': '{n} cortes',
  'cn_recent': 'Cortes recientes',
  'cn_ongoing': 'en curso',
  'cn_offline': 'Sin conexión',
  'cn_since': 'desde las {t}',
  'cn_cause_net': 'Internet caído',
  'cn_cause_local': 'Red desconectada',
  'cn_min': '{m} min',
  'cn_sec': '{s} s',
 },
 'de': {
  't_diskusage': 'Was füllt die Festplatte?',
  'desc__t_diskusage': 'Sieh nach, welche Ordner und Dateien am meisten Platz belegen. Es wird nichts gelöscht.',
  't_batthealth': 'Akkuzustand',
  'desc__t_batthealth': 'Wie viel seiner ursprünglichen Kapazität dein Akku noch hat und wie sich das entwickelt hat.',
  'du_sub': 'Wähle ein Laufwerk oder einen Ordner. Klick auf einen Ordner zeigt seinen Inhalt, ↗ öffnet ihn im Explorer. PulseDeck löscht hier nie etwas.',
  'du_pick': 'Wähle ein Laufwerk oder einen Ordner zum Scannen.',
  'du_folder': 'Ordner…',
  'du_scanning': 'Scanne… {n} Dateien · {size}',
  'du_done': '{size} in {n} Dateien · gescannt in {s} s',
  'du_cloud': 'Weitere {size} sind nur online (OneDrive) und belegen hier keinen Platz.',
  'du_skipped': '{n} Ordner konnten nicht gelesen werden (Windows hält sie privat).',
  'du_up': 'Nach oben',
  'du_files_here': 'Dateien in diesem Ordner',
  'du_folders': 'Ordner',
  'du_largest': 'Größte Dateien',
  'bh_sub': 'Aus dem eigenen Akkubericht von Windows gelesen. Keine Administratorrechte nötig.',
  'bh_loading': 'Akkubericht wird gelesen…',
  'bh_err': 'Windows konnte keinen Akkubericht erstellen.',
  'bh_none': 'Kein Akku gefunden.',
  'bh_health': 'Zustand',
  'bh_good': 'Gut',
  'bh_fair': 'Mittel: spürbar abgenutzt',
  'bh_poor': 'Abgenutzt: ein Austausch lohnt sich zu überlegen',
  'bh_design': 'Auslegungskapazität',
  'bh_full': 'Volle Ladekapazität',
  'bh_wear': 'Verschleiß',
  'bh_cycles': 'Ladezyklen',
  'bh_model': 'Akku',
  'bh_history': 'Kapazität im Zeitverlauf',
  'bh_report': 'Vollständigen Windows-Akkubericht speichern',
  'wf_ssid': 'Netzwerk',
  'wf_band': 'Band',
  'wf_channel': 'Kanal',
  'wf_standard': 'Standard',
  'wf_link': 'Verbindungsrate',
  'wf_hidden': 'Netzwerkname verborgen: Standortzugriff für Desktop-Apps erlauben, um ihn zu sehen',
  'wf_none': 'Nicht mit WLAN verbunden',
  'cn_title': 'Verbindung',
  'cn_monitor': 'Verbindung überwachen (Paketverlust und Ausfälle)',
  'cn_hint': 'Sendet alle 3 Sekunden einen winzigen Ping an 1.1.1.1 (an 8.8.8.8, falls dieser nicht antwortet), etwa 2 MB am Tag. Die Ergebnisse bleiben auf diesem PC.',
  'cn_notice_title': 'Verbindungsüberwachung',
  'cn_notice_sub': 'PulseDeck · erster Start',
  'cn_notice_body': 'PulseDeck sendet alle 3 Sekunden einen winzigen Ping an 1.1.1.1, um Latenz, Paketverlust und Ausfälle zu messen. Etwa 2 MB am Tag — die Ergebnisse bleiben nur auf diesem PC.',
  'cn_notice_live': 'Live:',
  'cn_notice_loss': 'Verlust {p}%',
  'cn_notice_keep': 'An lassen',
  'cn_notice_off': 'Ausschalten',
  'cn_notice_note': 'Jederzeit änderbar: Einstellungen → Verlauf → Verbindung',
  'cn_collect': 'Daten werden gesammelt: die ersten Minuten erscheinen gleich.',
  'cn_ping_avg': 'Ping Ø',
  'cn_loss': 'Paketverlust',
  'cn_loss5': 'Paketverlust (5 Min.)',
  'cn_jitter': 'Jitter',
  'cn_outages': '{n} Ausfälle',
  'cn_recent': 'Letzte Ausfälle',
  'cn_ongoing': 'andauernd',
  'cn_offline': 'Offline',
  'cn_since': 'seit {t}',
  'cn_cause_net': 'Internet ausgefallen',
  'cn_cause_local': 'Netzwerk getrennt',
  'cn_min': '{m} Min.',
  'cn_sec': '{s} s',
 },
 'fr': {
  't_diskusage': "Qu'est-ce qui remplit le disque ?",
  'desc__t_diskusage': "Voyez quels dossiers et fichiers prennent le plus de place. Rien n'est supprimé.",
  't_batthealth': 'Santé de la batterie',
  'desc__t_batthealth': "Quelle part de sa capacité d'origine votre batterie conserve, et son évolution dans le temps.",
  'du_sub': "Choisissez un lecteur ou un dossier. Cliquez sur un dossier pour voir son contenu ; ↗ l'ouvre dans l'Explorateur. PulseDeck ne supprime jamais rien ici.",
  'du_pick': 'Choisissez un lecteur ou un dossier à analyser.',
  'du_folder': 'Dossier…',
  'du_scanning': 'Analyse… {n} fichiers · {size}',
  'du_done': '{size} dans {n} fichiers · analysé en {s} s',
  'du_cloud': "{size} de plus sont uniquement en ligne (OneDrive) et n'occupent pas de place ici.",
  'du_skipped': "{n} dossiers n'ont pas pu être lus (Windows les garde privés).",
  'du_up': 'Remonter',
  'du_files_here': 'Fichiers de ce dossier',
  'du_folders': 'Dossiers',
  'du_largest': 'Plus gros fichiers',
  'bh_sub': "Lu dans le rapport de batterie de Windows lui-même. Aucun droit d'administrateur requis.",
  'bh_loading': 'Lecture du rapport de batterie…',
  'bh_err': "Windows n'a pas pu produire de rapport de batterie.",
  'bh_none': 'Aucune batterie trouvée.',
  'bh_health': 'Santé',
  'bh_good': 'Bonne',
  'bh_fair': 'Moyenne : nettement usée',
  'bh_poor': 'Usée : un remplacement mérite réflexion',
  'bh_design': 'Capacité nominale',
  'bh_full': 'Capacité de charge complète',
  'bh_wear': 'Usure',
  'bh_cycles': 'Cycles de charge',
  'bh_model': 'Batterie',
  'bh_history': 'Capacité dans le temps',
  'bh_report': 'Enregistrer le rapport de batterie complet de Windows',
  'wf_ssid': 'Réseau',
  'wf_band': 'Bande',
  'wf_channel': 'canal',
  'wf_standard': 'Norme',
  'wf_link': 'Débit de liaison',
  'wf_hidden': "Nom du réseau masqué : autorisez la localisation pour les applis de bureau pour l'afficher",
  'wf_none': 'Non connecté au Wi-Fi',
  'cn_title': 'Connexion',
  'cn_monitor': 'Surveiller la connexion (perte de paquets et coupures)',
  'cn_hint': "Envoie un minuscule ping à 1.1.1.1 toutes les 3 secondes (à 8.8.8.8 s'il ne répond pas), environ 2 Mo par jour. Les résultats restent sur ce PC.",
  'cn_notice_title': 'Surveillance de la connexion',
  'cn_notice_sub': 'PulseDeck · premier lancement',
  'cn_notice_body': "PulseDeck envoie un minuscule ping à 1.1.1.1 toutes les 3 secondes pour mesurer la latence, la perte de paquets et les coupures. Environ 2 Mo par jour — les résultats restent uniquement sur ce PC.",
  'cn_notice_live': 'En direct :',
  'cn_notice_loss': 'perte {p} %',
  'cn_notice_keep': 'Le laisser activé',
  'cn_notice_off': 'Le désactiver',
  'cn_notice_note': 'Modifiable à tout moment : Réglages → Historique → Connexion',
  'cn_collect': 'Collecte en cours : les premières minutes arrivent bientôt.',
  'cn_ping_avg': 'ping moyen',
  'cn_loss': 'perte de paquets',
  'cn_loss5': 'Perte de paquets (5 min)',
  'cn_jitter': 'gigue',
  'cn_outages': '{n} coupures',
  'cn_recent': 'Coupures récentes',
  'cn_ongoing': 'en cours',
  'cn_offline': 'Hors ligne',
  'cn_since': 'depuis {t}',
  'cn_cause_net': 'Internet coupé',
  'cn_cause_local': 'Réseau déconnecté',
  'cn_min': '{m} min',
  'cn_sec': '{s} s',
 },
 'it': {
  't_diskusage': 'Cosa riempie il disco?',
  'desc__t_diskusage': 'Scopri quali cartelle e file occupano più spazio. Non viene eliminato nulla.',
  't_batthealth': 'Salute della batteria',
  'desc__t_batthealth': 'Quanta della sua capacità originale conserva la batteria e come è cambiata nel tempo.',
  'du_sub': "Scegli un'unità o una cartella. Clic su una cartella per vederne il contenuto; ↗ la apre in Esplora file. PulseDeck qui non elimina mai nulla.",
  'du_pick': "Scegli un'unità o una cartella da analizzare.",
  'du_folder': 'Cartella…',
  'du_scanning': 'Analisi… {n} file · {size}',
  'du_done': '{size} in {n} file · analizzato in {s} s',
  'du_cloud': 'Altri {size} sono solo online (OneDrive) e qui non occupano spazio.',
  'du_skipped': 'Impossibile leggere {n} cartelle (Windows le tiene private).',
  'du_up': 'Su',
  'du_files_here': 'File in questa cartella',
  'du_folders': 'Cartelle',
  'du_largest': 'File più grandi',
  'bh_sub': 'Letto dal rapporto batteria di Windows stesso. Non servono permessi di amministratore.',
  'bh_loading': 'Lettura del rapporto batteria…',
  'bh_err': 'Windows non è riuscito a creare un rapporto batteria.',
  'bh_none': 'Nessuna batteria trovata.',
  'bh_health': 'Salute',
  'bh_good': 'Buona',
  'bh_fair': 'Discreta: usurata in modo evidente',
  'bh_poor': 'Usurata: vale la pena valutarne la sostituzione',
  'bh_design': 'Capacità di progetto',
  'bh_full': 'Capacità a carica completa',
  'bh_wear': 'Usura',
  'bh_cycles': 'Cicli di carica',
  'bh_model': 'Batteria',
  'bh_history': 'Capacità nel tempo',
  'bh_report': 'Salva il rapporto batteria completo di Windows',
  'wf_ssid': 'Rete',
  'wf_band': 'Banda',
  'wf_channel': 'canale',
  'wf_standard': 'Standard',
  'wf_link': 'Velocità di collegamento',
  'wf_hidden': 'Nome rete nascosto: consenti la posizione alle app desktop per vederlo',
  'wf_none': 'Non connesso al Wi-Fi',
  'cn_title': 'Connessione',
  'cn_monitor': 'Monitora la connessione (perdita di pacchetti e interruzioni)',
  'cn_hint': 'Invia un piccolissimo ping a 1.1.1.1 ogni 3 secondi (a 8.8.8.8 se quello non risponde), circa 2 MB al giorno. I risultati restano su questo PC.',
  'cn_notice_title': 'Monitoraggio della connessione',
  'cn_notice_sub': 'PulseDeck · primo avvio',
  'cn_notice_body': 'PulseDeck invia un piccolissimo ping a 1.1.1.1 ogni 3 secondi per misurare latenza, perdita di pacchetti e interruzioni. Circa 2 MB al giorno: i risultati restano solo su questo PC.',
  'cn_notice_live': 'Dal vivo:',
  'cn_notice_loss': 'perdita {p}%',
  'cn_notice_keep': 'Lascialo attivo',
  'cn_notice_off': 'Disattivalo',
  'cn_notice_note': 'Cambialo quando vuoi: Impostazioni → Cronologia → Connessione',
  'cn_collect': 'Raccolta dati: i primi minuti appariranno a breve.',
  'cn_ping_avg': 'ping medio',
  'cn_loss': 'perdita di pacchetti',
  'cn_loss5': 'Perdita di pacchetti (5 min)',
  'cn_jitter': 'jitter',
  'cn_outages': '{n} interruzioni',
  'cn_recent': 'Interruzioni recenti',
  'cn_ongoing': 'in corso',
  'cn_offline': 'Offline',
  'cn_since': 'dalle {t}',
  'cn_cause_net': 'Internet assente',
  'cn_cause_local': 'Rete disconnessa',
  'cn_min': '{m} min',
  'cn_sec': '{s} s',
 },
 'pt': {
  't_diskusage': 'O que está a encher o disco?',
  'desc__t_diskusage': 'Veja que pastas e ficheiros ocupam mais espaço. Nada é apagado.',
  't_batthealth': 'Saúde da bateria',
  'desc__t_batthealth': 'Quanto da capacidade original a sua bateria ainda tem e como isso mudou com o tempo.',
  'du_sub': 'Escolha uma unidade ou pasta. Clique numa pasta para ver o conteúdo; ↗ abre-a no Explorador. O PulseDeck nunca apaga nada aqui.',
  'du_pick': 'Escolha uma unidade ou pasta para analisar.',
  'du_folder': 'Pasta…',
  'du_scanning': 'A analisar… {n} ficheiros · {size}',
  'du_done': '{size} em {n} ficheiros · analisado em {s} s',
  'du_cloud': 'Mais {size} estão só online (OneDrive) e não ocupam espaço aqui.',
  'du_skipped': 'Não foi possível ler {n} pastas (o Windows mantém-nas privadas).',
  'du_up': 'Subir',
  'du_files_here': 'Ficheiros nesta pasta',
  'du_folders': 'Pastas',
  'du_largest': 'Maiores ficheiros',
  'bh_sub': 'Lido do próprio relatório de bateria do Windows. Não precisa de permissões de administrador.',
  'bh_loading': 'A ler o relatório de bateria…',
  'bh_err': 'O Windows não conseguiu criar um relatório de bateria.',
  'bh_none': 'Nenhuma bateria encontrada.',
  'bh_health': 'Saúde',
  'bh_good': 'Boa',
  'bh_fair': 'Razoável: visivelmente gasta',
  'bh_poor': 'Gasta: vale a pena pensar em substituí-la',
  'bh_design': 'Capacidade de fábrica',
  'bh_full': 'Capacidade de carga completa',
  'bh_wear': 'Desgaste',
  'bh_cycles': 'Ciclos de carga',
  'bh_model': 'Bateria',
  'bh_history': 'Capacidade ao longo do tempo',
  'bh_report': 'Guardar o relatório completo de bateria do Windows',
  'wf_ssid': 'Rede',
  'wf_band': 'Banda',
  'wf_channel': 'canal',
  'wf_standard': 'Norma',
  'wf_link': 'Velocidade de ligação',
  'wf_hidden': 'Nome da rede oculto: permita a localização a apps de ambiente de trabalho para o ver',
  'wf_none': 'Sem ligação Wi-Fi',
  'cn_title': 'Ligação',
  'cn_monitor': 'Monitorizar a ligação (perda de pacotes e quebras)',
  'cn_hint': 'Envia um ping minúsculo para 1.1.1.1 a cada 3 segundos (para 8.8.8.8 se esse não responder), cerca de 2 MB por dia. Os resultados ficam neste PC.',
  'cn_notice_title': 'Monitorização da ligação',
  'cn_notice_sub': 'PulseDeck · primeiro arranque',
  'cn_notice_body': 'O PulseDeck envia um ping minúsculo para 1.1.1.1 a cada 3 segundos para medir latência, perda de pacotes e quebras. Cerca de 2 MB por dia — os resultados ficam apenas neste PC.',
  'cn_notice_live': 'Ao vivo:',
  'cn_notice_loss': 'perda {p}%',
  'cn_notice_keep': 'Manter ligado',
  'cn_notice_off': 'Desligar',
  'cn_notice_note': 'Altere quando quiser: Definições → Histórico → Ligação',
  'cn_collect': 'A recolher dados: os primeiros minutos aparecem em breve.',
  'cn_ping_avg': 'ping médio',
  'cn_loss': 'perda de pacotes',
  'cn_loss5': 'Perda de pacotes (5 min)',
  'cn_jitter': 'jitter',
  'cn_outages': '{n} quebras',
  'cn_recent': 'Quebras recentes',
  'cn_ongoing': 'a decorrer',
  'cn_offline': 'Sem ligação',
  'cn_since': 'desde as {t}',
  'cn_cause_net': 'Internet em baixo',
  'cn_cause_local': 'Rede desligada',
  'cn_min': '{m} min',
  'cn_sec': '{s} s',
 },
 'ru': {
  't_diskusage': 'Чем занят диск?',
  'desc__t_diskusage': 'Посмотрите, какие папки и файлы занимают больше всего места. Ничего не удаляется.',
  't_batthealth': 'Состояние батареи',
  'desc__t_batthealth': 'Сколько исходной ёмкости сохранила батарея и как это менялось со временем.',
  'du_sub': 'Выберите диск или папку. Щёлкните папку, чтобы заглянуть внутрь; ↗ открывает её в Проводнике. PulseDeck здесь ничего не удаляет.',
  'du_pick': 'Выберите диск или папку для анализа.',
  'du_folder': 'Папка…',
  'du_scanning': 'Анализ… {n} файлов · {size}',
  'du_done': '{size} в {n} файлах · анализ за {s} с',
  'du_cloud': 'Ещё {size} хранятся только в сети (OneDrive) и не занимают место здесь.',
  'du_skipped': 'Не удалось прочитать папок: {n} (Windows держит их закрытыми).',
  'du_up': 'Вверх',
  'du_files_here': 'Файлы в этой папке',
  'du_folders': 'Папки',
  'du_largest': 'Самые большие файлы',
  'bh_sub': 'Из собственного отчёта Windows о батарее. Права администратора не нужны.',
  'bh_loading': 'Чтение отчёта о батарее…',
  'bh_err': 'Windows не удалось создать отчёт о батарее.',
  'bh_none': 'Батарея не найдена.',
  'bh_health': 'Состояние',
  'bh_good': 'Хорошее',
  'bh_fair': 'Среднее: заметно изношена',
  'bh_poor': 'Изношена: стоит подумать о замене',
  'bh_design': 'Проектная ёмкость',
  'bh_full': 'Ёмкость при полной зарядке',
  'bh_wear': 'Износ',
  'bh_cycles': 'Циклы зарядки',
  'bh_model': 'Батарея',
  'bh_history': 'Ёмкость со временем',
  'bh_report': 'Сохранить полный отчёт Windows о батарее',
  'wf_ssid': 'Сеть',
  'wf_band': 'Диапазон',
  'wf_channel': 'канал',
  'wf_standard': 'Стандарт',
  'wf_link': 'Скорость соединения',
  'wf_hidden': 'Имя сети скрыто: разрешите доступ к местоположению для классических приложений',
  'wf_none': 'Нет подключения к Wi-Fi',
  'cn_title': 'Соединение',
  'cn_monitor': 'Следить за соединением (потери пакетов и обрывы)',
  'cn_hint': 'Каждые 3 секунды отправляет крошечный пинг на 1.1.1.1 (на 8.8.8.8, если тот не отвечает), около 2 МБ в день. Результаты остаются на этом ПК.',
  'cn_notice_title': 'Мониторинг соединения',
  'cn_notice_sub': 'PulseDeck · первый запуск',
  'cn_notice_body': 'PulseDeck каждые 3 секунды отправляет крошечный пинг на 1.1.1.1, чтобы измерять задержку, потери пакетов и обрывы. Около 2 МБ в день — результаты остаются только на этом ПК.',
  'cn_notice_live': 'Сейчас:',
  'cn_notice_loss': 'потери {p}%',
  'cn_notice_keep': 'Оставить включённым',
  'cn_notice_off': 'Выключить',
  'cn_notice_note': 'Изменить можно в любой момент: Настройки → История → Соединение',
  'cn_collect': 'Сбор данных: первые минуты скоро появятся.',
  'cn_ping_avg': 'средний пинг',
  'cn_loss': 'потери пакетов',
  'cn_loss5': 'Потери пакетов (5 мин)',
  'cn_jitter': 'джиттер',
  'cn_outages': 'обрывов: {n}',
  'cn_recent': 'Недавние обрывы',
  'cn_ongoing': 'продолжается',
  'cn_offline': 'Нет связи',
  'cn_since': 'с {t}',
  'cn_cause_net': 'Нет интернета',
  'cn_cause_local': 'Сеть отключена',
  'cn_min': '{m} мин',
  'cn_sec': '{s} с',
 },
}
for _lng, _d in V215_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)
    TIP.setdefault(_lng, {}).update(_d)

# ── Labels that used to be hardcoded English (v2.15 polish) ──────────
POLISH_I18N = {
 'en': {
        'ap_bar_style': 'Bar style', 'style_glass': 'Glass pill', 'style_classic': 'Classic',
        'ap_transparent': 'Transparent background', 'ap_opacity': 'Dark-bg opacity',
        'ap_netunit': 'Network speed in', 'wx_unit': 'Temperature unit',
        'cell_net': 'Network', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Disk I/O',
        'cell_batt': 'Battery', 'cell_power': 'Power', 'cell_weather': 'Weather',
        'theme_default': 'Default'},
 'el': {
        'ap_bar_style': 'Στυλ μπάρας', 'style_glass': 'Γυάλινο pill', 'style_classic': 'Κλασικό',
        'ap_transparent': 'Διάφανο φόντο', 'ap_opacity': 'Αδιαφάνεια σκούρου',
        'ap_netunit': 'Ταχύτητα δικτύου σε', 'wx_unit': 'Μονάδα θερμοκρασίας',
        'cell_net': 'Δίκτυο', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Δίσκος (ανάγνωση/εγγραφή)',
        'cell_batt': 'Μπαταρία', 'cell_power': 'Κατανάλωση', 'cell_weather': 'Καιρός',
        'theme_default': 'Προεπιλογή', 't_gpureset': 'Επαναφορά οδηγού GPU',
        't_awake': 'Αποτροπή ύπνου'},
 'es': {
        'ap_bar_style': 'Estilo de barra', 'style_glass': 'Píldora de cristal', 'style_classic': 'Clásico',
        'ap_transparent': 'Fondo transparente', 'ap_opacity': 'Opacidad oscura',
        'ap_netunit': 'Velocidad de red en', 'wx_unit': 'Unidad de temperatura',
        'cell_net': 'Red', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Disco (lectura/escritura)',
        'cell_batt': 'Batería', 'cell_power': 'Consumo', 'cell_weather': 'Tiempo',
        'theme_default': 'Predeterminado', 't_gpureset': 'Reiniciar el controlador de GPU'},
 'de': {
        'ap_bar_style': 'Leistenstil', 'style_glass': 'Glas-Pille', 'style_classic': 'Klassisch',
        'ap_transparent': 'Transparenter Hintergrund', 'ap_opacity': 'Deckkraft dunkel',
        'ap_netunit': 'Netzwerktempo in', 'wx_unit': 'Temperatureinheit',
        'cell_net': 'Netzwerk', 'cell_wifi': 'WLAN', 'cell_disk': 'Datenträger (Lesen/Schreiben)',
        'cell_batt': 'Akku', 'cell_power': 'Leistung', 'cell_weather': 'Wetter',
        'theme_default': 'Standard'},
 'fr': {
        'ap_bar_style': 'Style de barre', 'style_glass': 'Pilule en verre', 'style_classic': 'Classique',
        'ap_transparent': 'Fond transparent', 'ap_opacity': 'Opacité sombre',
        'ap_netunit': 'Débit réseau en', 'wx_unit': 'Unité de température',
        'cell_net': 'Réseau', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Disque (lecture/écriture)',
        'cell_batt': 'Batterie', 'cell_power': 'Consommation', 'cell_weather': 'Météo',
        'theme_default': 'Par défaut'},
 'it': {
        'ap_bar_style': 'Stile barra', 'style_glass': 'Pillola in vetro', 'style_classic': 'Classico',
        'ap_transparent': 'Sfondo trasparente', 'ap_opacity': 'Opacità scura',
        'ap_netunit': 'Velocità di rete in', 'wx_unit': 'Unità di temperatura',
        'cell_net': 'Rete', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Disco (lettura/scrittura)',
        'cell_batt': 'Batteria', 'cell_power': 'Consumo', 'cell_weather': 'Meteo',
        'theme_default': 'Predefinito'},
 'pt': {
        'ap_bar_style': 'Estilo da barra', 'style_glass': 'Pílula de vidro', 'style_classic': 'Clássico',
        'ap_transparent': 'Fundo transparente', 'ap_opacity': 'Opacidade escura',
        'ap_netunit': 'Velocidade de rede em', 'wx_unit': 'Unidade de temperatura',
        'cell_net': 'Rede', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Disco (leitura/escrita)',
        'cell_batt': 'Bateria', 'cell_power': 'Consumo', 'cell_weather': 'Tempo',
        'theme_default': 'Predefinido', 't_gpureset': 'Reiniciar o controlador da GPU'},
 'ru': {
        'ap_bar_style': 'Стиль панели', 'style_glass': 'Стеклянная пилюля', 'style_classic': 'Классический',
        'ap_transparent': 'Прозрачный фон', 'ap_opacity': 'Непрозр. тёмного',
        'ap_netunit': 'Скорость сети в', 'wx_unit': 'Единица температуры',
        'cell_net': 'Сеть', 'cell_wifi': 'Wi-Fi', 'cell_disk': 'Диск (чтение/запись)',
        'cell_batt': 'Батарея', 'cell_power': 'Потребление', 'cell_weather': 'Погода',
        'theme_default': 'По умолчанию'},
}
for _lng, _d in POLISH_I18N.items():
    CUST_LABELS.setdefault(_lng, {}).update(_d)

# Cell metadata for the Metrics tab (id -> friendly name, icon glyph, config key)
CELL_META = (
    ('cpu',     'CPU',         '💻', 'show_cpu'),
    ('ram',     'RAM',         '📏', 'show_ram'),
    ('gpu',     'GPU',         'GPU_CARD', 'show_gpu'),
    ('net',     'Network',     '🌐', 'show_net'),
    ('wifi',    'Wi-Fi',       '🛜', 'show_wifi'),
    ('disk',    'Disk I/O',    '💾', 'show_disk'),
    ('batt',    'Battery',     '🔋', 'show_batt'),
    ('power',   'Power',       '⚡', 'show_power'),
    ('weather', 'Weather',     '⛅', 'show_weather'),
)
DEFAULT_CELL_ORDER = [c[0] for c in CELL_META]
# Customize Window theme (matches the future PulseDeck dashboard)
CUST_THEME = {
    'bg':       '#0b0f18',
    'bg2':      '#131a28',
    'panel':    '#161b22',
    'line':     '#2d333b',
    'text':     '#ecf2f8',
    'muted':    '#8a9cba',
    'cyan':     '#3fc3ff',
    'blue':     '#58a6ff',
    'green':    '#3fb950',
    'orange':   '#ffa657',
    'red':      '#f85149',
    'magenta':  '#d96bff',
    'titlebar': '#0a1018',
}
RELEASES_URL = 'https://github.com/FokionPapanikolaou/PulseDeck/releases/latest'
RELEASES_API = 'https://api.github.com/repos/FokionPapanikolaou/PulseDeck/releases/latest'

def _ver_tuple(s):
    out = []
    for p in str(s).replace('-', '.').split('.'):
        n = ''.join(ch for ch in p if ch.isdigit())
        out.append(int(n) if n else 0)
    return tuple(out)
BG_TRANSP = {
 'en':'Transparent','el':'Διάφανο','es':'Transparente','de':'Transparent',
 'fr':'Transparent','it':'Trasparente','pt':'Transparente','ru':'Прозрачный',
}

DONATE_THANKS = {
 'en':'Thank you for your support! 🙏','el':'Ευχαριστώ για τη στήριξη! 🙏',
 'es':'¡Gracias por tu apoyo! 🙏','de':'Danke für deine Unterstützung! 🙏',
 'fr':'Merci de votre soutien ! 🙏','it':'Grazie per il supporto! 🙏',
 'pt':'Obrigado pelo apoio! 🙏','ru':'Спасибо за поддержку! 🙏',
}

HINTS = {
 'en':'Settings are in the tray icon (bottom-right). Right-click it.',
 'el':'Οι ρυθμίσεις είναι στο εικονίδιο της μπάρας (κάτω δεξιά). Κάνε δεξί κλικ.',
 'es':'Los ajustes están en el icono de la bandeja (abajo dcha.). Clic derecho.',
 'de':'Einstellungen im Tray-Symbol (unten rechts). Rechtsklick darauf.',
 'fr':'Les réglages sont dans l’icône de la barre (en bas à droite). Clic droit.',
 'it':'Le impostazioni sono nell’icona del tray (in basso a destra). Clic destro.',
 'pt':'As definições estão no ícone da bandeja (canto inf. dir.). Clique direito.',
 'ru':'Настройки — в значке в трее (внизу справа). Нажмите правой кнопкой.',
}

def detect_language():
    """Map the Windows UI language to one we support; fall back to English."""
    try:
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff
        return {0x09:'en', 0x08:'el', 0x0a:'es', 0x07:'de', 0x0c:'fr',
                0x10:'it', 0x16:'pt', 0x19:'ru'}.get(lid, 'en')
    except Exception as _swallowed:
        _note('detect_language', _swallowed)
        return 'en'

# ── Single-instance guard ──────────────────────────────────────────────
def already_running(wait=0.0, name='Global\\PulseDeck_SingleInstance'):
    """Create a named mutex; if it already exists, another copy is running.

    wait: seconds to keep retrying - used when we relaunch ourselves, where
    the old process may still be shutting down and holding the mutex."""
    ERROR_ALREADY_EXISTS = 183
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    deadline = time.monotonic() + wait
    while True:
        # Global\ prefix so it's unique across the whole session
        h = kernel32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
            return False        # ours now; the handle stays open for the process lifetime
        # drop our handle to the other copy's mutex, or it could never go away
        if h:
            kernel32.CloseHandle(h)
        if time.monotonic() >= deadline:
            return True
        time.sleep(0.25)

# ── Windows work area ──────────────────────────────────────────────────
class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

def get_taskbar_info():
    rect = RECT()
    ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    taskbar_h = screen_h - rect.bottom
    return rect.bottom, max(taskbar_h, 40), screen_w

def list_drives():
    """Fixed drive letters with a filesystem, e.g. ['C:', 'D:']."""
    out = []
    try:
        for p in psutil.disk_partitions(all=False):
            dev = (p.device or '').rstrip('\\')
            if dev and p.fstype and 'cdrom' not in (p.opts or ''):
                out.append(dev)
    except Exception as _swallowed:
        _note('list_drives', _swallowed)
    return out

def get_total_vram_gb():
    """Total dedicated VRAM of the discrete GPU (GB), read from the display
    adapter registry keys. Returns the largest adapter's memory. None if absent."""
    base = r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    best = 0
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(k, i); i += 1
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                sk = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base + '\\' + sub)
                for name in ('HardwareInformation.qwMemorySize',
                             'HardwareInformation.MemorySize'):
                    try:
                        val, _ = winreg.QueryValueEx(sk, name)
                        if isinstance(val, bytes):
                            val = int.from_bytes(val, 'little')
                        best = max(best, int(val))
                        break
                    except (FileNotFoundError, OSError, ValueError):
                        continue
                winreg.CloseKey(sk)
            except OSError:
                pass
        winreg.CloseKey(k)
    except OSError:
        pass
    return (best / 1073741824) if best else None

# ── Power consumption estimate (v2.7) ──────────────────────────────────
# Reports a best-effort live wattage figure for CPU + GPU.
# Strategy, in order of accuracy:
#   1) NVIDIA NVML (via nvidia-smi)  -> exact GPU power if NVIDIA
#   2) Battery discharge rate         -> exact full-system power on laptops
#   3) Estimate: TDP × utilisation%   -> universal fallback (~15% accuracy)
#
# The TDP tables are intentionally short and approximate — a 65/95/105/125W
# CPU classification is enough for the bar (precision isn't the point; trends
# are). For the GPU we use a small map of recent AMD/NVIDIA cards and fall
# back to 150W generic.

_CPU_TDP_HINTS = (
    # patterns -> TDP watts
    ('Core i3', 65), ('Core i5', 65), ('Core i7', 125), ('Core i9', 125),
    ('Ryzen 3', 65), ('Ryzen 5', 65), ('Ryzen 7', 105),
    ('Ryzen 9 7950', 170), ('Ryzen 9 7900', 170), ('Ryzen 9 5950', 105),
    ('Ryzen 9 5900', 105), ('Ryzen Threadripper', 280),
    ('Atom', 10), ('Celeron', 15), ('Pentium', 35), ('Xeon', 150),
    ('AMD A', 65), ('FX-', 95),
)
_GPU_TDP_HINTS = (
    # pattern -> TDP watts
    ('RTX 4090', 450), ('RTX 4080', 320), ('RTX 4070 Ti', 285), ('RTX 4070', 200),
    ('RTX 4060 Ti', 165), ('RTX 4060', 115), ('RTX 4050', 115),
    ('RTX 3090', 350), ('RTX 3080', 320), ('RTX 3070', 220),
    ('RTX 3060 Ti', 200), ('RTX 3060', 170), ('RTX 3050', 130),
    ('RTX 2080', 215), ('RTX 2070', 175), ('RTX 2060', 160),
    ('GTX 1660', 120), ('GTX 1650', 75), ('GTX 1060', 120),
    # AMD
    ('RX 9070', 220), ('RX 9060', 160), ('RX 7900 XTX', 355), ('RX 7900 XT', 315),
    ('RX 7800 XT', 263), ('RX 7700 XT', 245), ('RX 7600', 165),
    ('RX 6950', 335), ('RX 6900', 300), ('RX 6800', 250), ('RX 6700', 230),
    ('RX 6600', 132), ('RX 6500', 107),
    # Intel
    ('Arc A770', 225), ('Arc A750', 225), ('Arc A580', 175), ('Arc A380', 75),
    # Integrated / generic
    ('Vega', 15), ('UHD Graphics', 15), ('Iris', 25), ('Radeon Graphics', 15),
)

def _match_tdp(name, hints, default):
    if not name: return default
    up = str(name)
    for pat, w in hints:
        if pat.lower() in up.lower():
            return w
    return default

def get_cpu_tdp_w(name):
    return _match_tdp(name, _CPU_TDP_HINTS, 65)

def get_gpu_tdp_w(name):
    return _match_tdp(name, _GPU_TDP_HINTS, 150)

_NVSMI_OK = None   # None = untested, False = missing (never retry), True = works

def _nvidia_smi_stats():
    """Return (power_w, temp_c) via a single nvidia-smi call, or (None, None).
    Caches availability: spawning a subprocess every poll on systems WITHOUT
    nvidia-smi (AMD/Intel) cost 10-50 ms on the calling thread per tick and
    caused visible UI stutter. Power and temperature are queried together so
    _SlowPoller only pays that cost once per tick, not twice."""
    global _NVSMI_OK
    if _NVSMI_OK is False:
        return None, None
    nv = _nvidia_smi_exe()
    if not nv:
        _NVSMI_OK = False
        return None, None
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        r = subprocess.run(
            [nv, '--query-gpu=power.draw,temperature.gpu',
             '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=2, startupinfo=si)
        out = (r.stdout or '').strip().splitlines()
        if out:
            _NVSMI_OK = True
            parts = [p.strip() for p in out[0].split(',')]
            power = float(parts[0]) if parts and parts[0] else None
            temp = float(parts[1]) if len(parts) > 1 and parts[1] else None
            return power, temp
        _NVSMI_OK = False
    except Exception:
        _NVSMI_OK = False
    return None, None

def _nvidia_smi_power():
    """Return GPU power draw in watts via nvidia-smi, or None.
    Kept as a thin wrapper for the startup diagnostics probe;  _SlowPoller
    itself calls _nvidia_smi_stats() directly to also get temperature."""
    return _nvidia_smi_stats()[0]

_LHM_OK = None      # None = untested, False = unavailable (never retry), True = works
_LHM_COMPUTER = None   # cached LibreHardwareMonitor.Hardware.Computer instance
# LhmWarmup and _SlowPoller both call in on the first request, and the CLR
# load (~0.8 s) outlasts a poll tick: unserialized, both opened a Computer
# and the first one was never closed
_LHM_LOCK = threading.Lock()

def _lhm_gpu_temp():
    with _LHM_LOCK:
        return _lhm_gpu_temp_locked()

def _lhm_gpu_temp_locked():
    """Return AMD/Intel GPU core temperature in °C via LibreHardwareMonitor,
    or None. NVIDIA GPUs use nvidia-smi instead (exact, no admin, cheaper) —
    this is the fallback for vendors nvidia-smi can't cover.

    No admin needed: unlike CPU temperature (which needs a kernel MSR driver
    that Windows' Memory Integrity/VBS blocks on many modern PCs), GPU vendor
    telemetry is exposed through user-mode driver APIs. Caches availability
    like _nvidia_smi_stats() — a failed .NET/DLL load is retried once, then
    given up on for the rest of the process lifetime."""
    global _LHM_OK, _LHM_COMPUTER
    if _LHM_OK is False:
        return None
    try:
        if _LHM_COMPUTER is None:
            lhm_dir = os.path.join(_base_dir(), 'lhm')
            if not _verify_lhm_dlls(lhm_dir):
                # missing/tampered DLLs: degrade exactly like a missing
                # LibreHardwareMonitor (no hardware sensors), never load
                _LHM_OK = False
                return None
            if lhm_dir not in sys.path:
                sys.path.insert(0, lhm_dir)
            import clr
            clr.AddReference(os.path.join(lhm_dir, 'LibreHardwareMonitorLib.dll'))
            from LibreHardwareMonitor.Hardware import Computer, SensorType
            computer = Computer()
            computer.IsGpuEnabled = True
            computer.Open()
            _LHM_COMPUTER = computer
        from LibreHardwareMonitor.Hardware import SensorType
        for hw in _LHM_COMPUTER.Hardware:
            hw.Update()
            for s in hw.Sensors:
                if s.SensorType == SensorType.Temperature and 'core' in s.Name.lower():
                    val = s.Value
                    # some iGPUs expose the sensor but read a hard 0 (no real
                    # telemetry) — showing "0°C" would look broken, skip it
                    if val is not None and float(val) > 0:
                        _LHM_OK = True
                        return float(val)
        # loaded fine but no GPU temp sensor found (e.g. no dGPU) — don't
        # treat as a hard failure, just nothing to report this tick
        if _LHM_OK is None:
            _LHM_OK = True
        return None
    except Exception:
        _LHM_OK = False
        _LHM_COMPUTER = None
        return None

def _battery_discharge_w():
    """Return discharge wattage from battery (positive value), or None.
    Uses GetSystemPowerStatus + per-battery WMI if available."""
    try:
        import ctypes.wintypes as _wt
        class SPS(ctypes.Structure):
            _fields_ = [('ACLineStatus', ctypes.c_ubyte),
                        ('BatteryFlag', ctypes.c_ubyte),
                        ('BatteryLifePercent', ctypes.c_ubyte),
                        ('SystemStatusFlag', ctypes.c_ubyte),
                        ('BatteryLifeTime', _wt.DWORD),
                        ('BatteryFullLifeTime', _wt.DWORD)]
        sps = SPS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            return None
        if sps.ACLineStatus == 1:
            return None  # on AC, can't read discharge
        # Walk WMI Win32_Battery for EstimatedRunTime + DesignCapacity
        # to compute rate. Simpler: psutil already exposes secsleft.
        b = psutil.sensors_battery()
        if not b or b.power_plugged:
            return None
        # Without instantaneous discharge rate, we can't compute exact watts.
        # Return None so the estimate path is used instead.
    except Exception as _swallowed:
        _note('_battery_discharge_w', _swallowed)
        return None
    return None

def get_power_estimate(cpu_util, gpu_util, cpu_name='', gpu_name='', nvidia_w=None):
    """Return {'cpu': float, 'gpu': float, 'total': float, 'source': str}.

    cpu_util, gpu_util are percentages (0..100). source is one of:
      'nvml'      — GPU value came from nvidia-smi (exact); CPU estimated
      'battery'   — battery discharge rate (laptops); whole system
      'estimate'  — TDP × utilisation (~15% accuracy)
    nvidia_w: cached watt reading from _SlowPoller (avoids blocking the main thread).
    """
    cpu_tdp = get_cpu_tdp_w(cpu_name)
    gpu_tdp = get_gpu_tdp_w(gpu_name)
    # idle baseline: ~10-15% of TDP for CPU, ~8-12% for GPU (PCIe + memory)
    cpu_idle = cpu_tdp * 0.12
    gpu_idle = gpu_tdp * 0.10
    cpu_w = cpu_idle + (cpu_tdp - cpu_idle) * max(0.0, min(100.0, float(cpu_util or 0))) / 100.0
    nvml = nvidia_w  # pre-fetched by _SlowPoller; never blocks the main thread
    if nvml is not None:
        return {'cpu': cpu_w, 'gpu': nvml, 'total': cpu_w + nvml, 'source': 'nvml',
                'cpu_tdp': cpu_tdp, 'gpu_tdp': gpu_tdp}
    batt = _battery_discharge_w()
    if batt is not None:
        # whole-system; expose as 'total', leave components blank
        return {'cpu': None, 'gpu': None, 'total': batt, 'source': 'battery',
                'cpu_tdp': cpu_tdp, 'gpu_tdp': gpu_tdp}
    gpu_w = gpu_idle + (gpu_tdp - gpu_idle) * max(0.0, min(100.0, float(gpu_util or 0))) / 100.0
    return {'cpu': cpu_w, 'gpu': gpu_w, 'total': cpu_w + gpu_w, 'source': 'estimate',
            'cpu_tdp': cpu_tdp, 'gpu_tdp': gpu_tdp}

def get_gpu_name():
    """Return the primary discrete GPU name from the display adapter registry."""
    candidates = []
    base = r'SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
        i = 0
        while True:
            try: sub = winreg.EnumKey(k, i); i += 1
            except OSError: break
            if not sub.isdigit(): continue
            try:
                sk = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base + '\\' + sub)
                try:
                    name, _ = winreg.QueryValueEx(sk, 'DriverDesc')
                    # try to read the qwMemorySize so we can rank by VRAM
                    mem = 0
                    for vn in ('HardwareInformation.qwMemorySize',
                               'HardwareInformation.MemorySize'):
                        try:
                            v, _ = winreg.QueryValueEx(sk, vn)
                            if isinstance(v, bytes):
                                v = int.from_bytes(v, 'little')
                            mem = max(mem, int(v))
                            break
                        except (FileNotFoundError, OSError, ValueError):
                            continue
                    candidates.append((name, mem))
                finally:
                    winreg.CloseKey(sk)
            except (FileNotFoundError, OSError):
                continue
        winreg.CloseKey(k)
    except OSError:
        pass
    # Prefer the adapter with the largest VRAM (i.e. the discrete one)
    candidates.sort(key=lambda x: x[1], reverse=True)
    for name, _mem in candidates:
        # skip pure-iGPU labels if a discrete option exists
        if name:
            return name
    return ''

# ── Live bottleneck analysis (v2.8) ────────────────────────────────────
# Identify which component is the current limiting factor, using only the OS
# performance metrics the widget already gathers. This is *live* load analysis
# (which resource is pegged right now), NOT a static "your CPU is weaker than
# your GPU" benchmark score — that needs a hardware database and can't be
# derived from the OS.
def analyze_bottleneck(cpu, percpu, gpu, ram, vram_pct, disk_active):
    """Return the live limiting component as a dict.

    Inputs are smoothed 0-100 percentages; any may be None when unavailable.
    `percpu` is the per-core utilisation list (catches single-thread loads
    that hide behind a low average). Returns:
        {'key':     'cpu'|'gpu'|'ram'|'vram'|'disk'|'balanced'|'idle',
         'load':    float | None,   # the limiter's utilisation %
         'metrics': str}            # e.g. "CPU 98%  ·  GPU 61%  ·  RAM 44%"
    """
    def _n(x):
        return None if x is None else max(0.0, min(100.0, float(x)))
    cpu = _n(cpu); gpu = _n(gpu); ram = _n(ram)
    vram_pct = _n(vram_pct); disk_active = _n(disk_active)
    max_core = max(percpu) if percpu else None

    # one-line metric summary for the UI
    bits = []
    if cpu is not None:         bits.append(f'CPU {cpu:.0f}%')
    if gpu is not None:         bits.append(f'GPU {gpu:.0f}%')
    if ram is not None:         bits.append(f'RAM {ram:.0f}%')
    if vram_pct is not None:    bits.append(f'VRAM {vram_pct:.0f}%')
    if disk_active is not None: bits.append(f'Disk {disk_active:.0f}%')
    metrics = '  ·  '.join(bits)

    # effective CPU load: a single pegged core bottlenecks too (single-thread
    # games sit at ~100% on one core while the average looks low)
    cpu_eff = cpu
    if cpu_eff is not None and max_core is not None:
        cpu_eff = max(cpu_eff, max_core)

    # idle: nothing is really working and memory isn't tight
    busy = any(v is not None and v >= 20 for v in (cpu_eff, gpu, disk_active))
    if (not busy and (ram is None or ram < 85)
            and (vram_pct is None or vram_pct < 90)):
        return {'key': 'idle', 'load': None, 'metrics': metrics}

    # memory exhaustion first — it causes the worst stutter / swapping
    if vram_pct is not None and vram_pct >= 95:
        return {'key': 'vram', 'load': vram_pct, 'metrics': metrics}
    if ram is not None and ram >= 90:
        return {'key': 'ram', 'load': ram, 'metrics': metrics}
    # disk I/O wait
    if disk_active is not None and disk_active >= 85:
        return {'key': 'disk', 'load': disk_active, 'metrics': metrics}
    # GPU-bound: GPU pegged while the CPU still has headroom (classic gaming)
    if gpu is not None and gpu >= 97 and (cpu_eff is None or cpu_eff < 90):
        return {'key': 'gpu', 'load': gpu, 'metrics': metrics}
    # CPU-bound: whole CPU saturated or a single thread maxed out
    if cpu_eff is not None and (cpu_eff >= 90
                                or (max_core is not None and max_core >= 98)):
        return {'key': 'cpu', 'load': cpu_eff, 'metrics': metrics}
    # GPU pegged with the CPU also high → the GPU is still the wall
    if gpu is not None and gpu >= 97:
        return {'key': 'gpu', 'load': gpu, 'metrics': metrics}
    # everything has headroom
    return {'key': 'balanced', 'load': None, 'metrics': metrics}

# ── System Info collector (v2.7) ───────────────────────────────────────
# Gathers a comprehensive read-only snapshot of the machine for display in
# the "System" tab. No admin needed; falls back gracefully when a field
# isn't available.

def _wmi_query(cls, *cols):
    """Lightweight WMI via PowerShell (no admin needed). Returns list of dicts."""
    try:
        attrs = ','.join(cols) if cols else '*'
        cmd = [_powershell_exe(), '-NoProfile', '-NonInteractive', '-Command',
               f"Get-CimInstance -ClassName {cls} | Select-Object {attrs} | ConvertTo-Json -Compress -Depth 2"]
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        # 20 s (not 6 s): on some machines the WMI/CIM subsystem is "cold" and
        # the *first* Get-CimInstance can take 10-12 s to warm up. A short
        # timeout killed that first query, so the whole System tab came back
        # empty. Once warmed, subsequent queries return in well under a second.
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, startupinfo=si)
        if not r.stdout: return []
        data = json.loads(r.stdout)
        return data if isinstance(data, list) else [data]
    except Exception as _swallowed:
        _note('_wmi_query', _swallowed)
        return []

def _wmi_batch():
    """Fetch every system-info CIM class in ONE PowerShell process.

    Spawning a separate PowerShell per class is punishingly slow on some
    laptops — each launch costs ~5-7 s, so the ~10 classes the System tab
    needs added up to ~70 s. Running them all in a single invocation pays
    that startup cost exactly once (~10 s total). ReleaseDate is formatted
    to a plain yyyy-MM-dd string here so the CIM /Date(…)/ wrapper never
    reaches Python. Returns {key: [rows…]} with [] for anything that failed.
    """
    keys = ('cpu', 'mem', 'gpu', 'os', 'cs', 'mobo', 'bios',
            'audio', 'optical', 'battery', 'monitors', 'drives', 'tpm',
            'memarray', 'activation', 'tpmpnp', 'phys')
    empty = {k: [] for k in keys}
    ps = (
        "$ErrorActionPreference='SilentlyContinue';$o=[ordered]@{};"
        "$o['cpu']=@(Get-CimInstance Win32_Processor|Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed,L2CacheSize,L3CacheSize,SocketDesignation,Manufacturer,VirtualizationFirmwareEnabled);"
        "$o['mem']=@(Get-CimInstance Win32_PhysicalMemory|Select-Object Capacity,Speed,Manufacturer,PartNumber,DeviceLocator,SMBIOSMemoryType,ConfiguredClockSpeed);"
        "$o['memarray']=@(Get-CimInstance Win32_PhysicalMemoryArray|Select-Object MemoryDevices,MaxCapacity,MaxCapacityEx);"
        "$o['gpu']=@(Get-CimInstance Win32_VideoController|Select-Object Name,AdapterRAM,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate,VideoProcessor,AdapterCompatibility,CurrentBitsPerPixel,@{n='DriverDate';e={if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}else{''}}});"
        "$o['os']=@(Get-CimInstance Win32_OperatingSystem|Select-Object Caption,Version,BuildNumber,OSArchitecture,@{n='InstallDate';e={if($_.InstallDate){$_.InstallDate.ToString('yyyy-MM-dd')}else{''}}});"
        "$o['activation']=@(Get-CimInstance SoftwareLicensingProduct -Filter \"ApplicationID='55c92734-d682-4d71-983e-d6ec3f16059f' AND PartialProductKey IS NOT NULL\"|Select-Object LicenseStatus,Description);"
        "$o['cs']=@(Get-CimInstance Win32_ComputerSystem|Select-Object Manufacturer,Model,SystemFamily,SystemType,PCSystemType,Name,UserName,Domain,PartOfDomain,Workgroup);"
        "$o['mobo']=@(Get-CimInstance Win32_BaseBoard|Select-Object Manufacturer,Product,Version,SerialNumber);"
        "$o['bios']=@(Get-CimInstance Win32_BIOS|Select-Object Manufacturer,SMBIOSBIOSVersion,@{n='ReleaseDate';e={if($_.ReleaseDate){$_.ReleaseDate.ToString('yyyy-MM-dd')}else{''}}});"
        "$o['audio']=@(Get-CimInstance Win32_SoundDevice|Select-Object Name,Manufacturer,Status);"
        "$o['optical']=@(Get-CimInstance Win32_CDROMDrive|Select-Object Name,Manufacturer,MediaType,Drive);"
        "$o['battery']=@(Get-CimInstance Win32_Battery|Select-Object Name,Chemistry,DesignVoltage);"
        "$o['drives']=@(Get-CimInstance Win32_DiskDrive|Select-Object Model,Size,InterfaceType,MediaType,Partitions,Status);"
        # Physical-disk health. HealthStatus/MediaType/BusType need no rights;
        # Temperature/Wear/PowerOnHours come back null unless elevated, which
        # the UI reports rather than hiding. Costs ~1.2 s on a 4-drive machine.
        "$o['phys']=@(Get-PhysicalDisk|ForEach-Object{$r=$_|Get-StorageReliabilityCounter;[PSCustomObject]@{Name=$_.FriendlyName;Media=$_.MediaType;Bus=$_.BusType;Health=$_.HealthStatus;Oper=$_.OperationalStatus;Size=$_.Size;Temp=$r.Temperature;Wear=$r.Wear;Hours=$r.PowerOnHours}});"
        "$o['tpm']=@(Get-CimInstance -Namespace root/cimv2/Security/MicrosoftTpm -ClassName Win32_Tpm|Select-Object IsEnabled_InitialValue,IsActivated_InitialValue,SpecVersion,ManufacturerIdTxt);"
        "$o['tpmpnp']=@(Get-CimInstance Win32_PnPEntity -Filter \"Name LIKE 'Trusted Platform Module%'\"|Select-Object Name);"
        "$o['monitors']=@(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorID|Select-Object ManufacturerName,UserFriendlyName,ProductCodeID,YearOfManufacture);"
        "$o|ConvertTo-Json -Depth 4 -Compress"
    )
    try:
        cmd = [_powershell_exe(), '-NoProfile', '-NonInteractive', '-Command', ps]
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        # 60 s: the very first (cold) call after boot can be slow, especially
        # while the widget's other background probes are running. A timeout
        # here would drop every WMI-based section at once, so we err generous —
        # this runs off the UI thread behind a spinner, so a long worst case is
        # invisible in the common (warm, ~10 s) path.
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, startupinfo=si)
        if not r.stdout:
            return empty
        data = json.loads(r.stdout)
        out = {}
        for k in keys:
            v = data.get(k)
            if v is None:
                v = []
            elif not isinstance(v, list):
                v = [v]
            out[k] = v
        return out
    except Exception as _swallowed:
        _note('_wmi_batch', _swallowed)
        return empty

def _reg_bios_info():
    """Motherboard / BIOS / system identity straight from the registry — fast,
    admin-free and always available. Used as a fallback because the WMI batch
    can intermittently return these classes empty under load."""
    out = {}
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                           r'HARDWARE\DESCRIPTION\System\BIOS')
        def _g(name):
            try:
                v, _ = winreg.QueryValueEx(k, name)
                return str(v).strip()
            except OSError:
                return ''
        out = {
            'bb_mfr': _g('BaseBoardManufacturer'),
            'bb_product': _g('BaseBoardProduct'),
            'bb_version': _g('BaseBoardVersion'),
            'bios_vendor': _g('BIOSVendor'),
            'bios_version': _g('BIOSVersion'),
            'bios_date': _g('BIOSReleaseDate'),
            'sys_mfr': _g('SystemManufacturer'),
            'sys_product': _g('SystemProductName'),
            'sys_family': _g('SystemFamily'),
        }
        winreg.CloseKey(k)
    except OSError:
        pass
    return out

def _human_bytes(n):
    n = float(n or 0)
    for u in ('B','KB','MB','GB','TB','PB'):
        if n < 1024: return f'{n:.1f} {u}' if u != 'B' else f'{int(n)} {u}'
        n /= 1024
    return f'{n:.1f} EB'

def _uptime_str():
    try:
        secs = int(time.time() - psutil.boot_time())
        d, r = divmod(secs, 86400); h, r = divmod(r, 3600); m, _ = divmod(r, 60)
        if d: return f'{d}d {h}h {m}m'
        if h: return f'{h}h {m}m'
        return f'{m}m'
    except Exception as _swallowed:
        _note('_uptime_str', _swallowed)
        return '—'

def collect_system_info():
    """Snapshot of CPU/RAM/GPU/OS/Disk/Network info. Best-effort."""
    out = {'cpu': {}, 'ram': {}, 'gpu': [], 'os': {}, 'disks': [], 'net': [],
           'mobo': {}, 'bios': {}, 'audio': [], 'monitors': [], 'optical': [],
           'machine': {}, 'battery': {}, 'drives': [], 'security': {},
           'net_info': {}}
    # One PowerShell process fetches every CIM class at once (see _wmi_batch);
    # doing them one-by-one cost ~70 s on slower laptops.
    W = _wmi_batch()
    # WMI can return some classes empty under load. mem/mobo/cs should always
    # exist on a real PC — if any came back empty, run once more and merge the
    # two results (fill blanks) so sections like RAM speed don't vanish.
    if not (W.get('mem') and W.get('mobo') and W.get('cs')):
        W2 = _wmi_batch()
        for _k in list(W):
            if not W.get(_k) and W2.get(_k):
                W[_k] = W2[_k]
    # SMBIOS-based classes (esp. Win32_PhysicalMemory) can come back empty from
    # the big combined batch under load even though a small dedicated query
    # succeeds. Fall back to those so RAM speed/type never go missing.
    if not W.get('mem'):
        W['mem'] = _wmi_query('Win32_PhysicalMemory', 'Capacity', 'Speed',
                              'Manufacturer', 'PartNumber', 'DeviceLocator',
                              'SMBIOSMemoryType', 'ConfiguredClockSpeed')
    if not W.get('memarray'):
        W['memarray'] = _wmi_query('Win32_PhysicalMemoryArray', 'MemoryDevices',
                                   'MaxCapacity', 'MaxCapacityEx')
    # Registry copy of motherboard / BIOS / system identity — always available,
    # so these sections survive even if WMI returns them empty under load.
    REG = _reg_bios_info()
    # ── Machine (make / model — e.g. "HP Laptop 15-bw0xx") ──
    try:
        cs = W['cs']
        if cs:
            c = cs[0]
            PC_TYPE = {1: 'Desktop', 2: 'Laptop', 3: 'Workstation',
                       4: 'Enterprise Server', 5: 'SOHO Server',
                       6: 'Appliance PC', 7: 'Performance Server', 8: 'Tablet'}
            # UserName comes as DOMAIN\user — show just the user part
            user = str(c.get('UserName', '') or '').strip()
            if '\\' in user: user = user.split('\\')[-1]
            out['machine'] = {
                'manufacturer': str(c.get('Manufacturer', '') or '').strip(),
                'model': str(c.get('Model', '') or '').strip(),
                'family': str(c.get('SystemFamily', '') or '').strip(),
                'type': str(c.get('SystemType', '') or '').strip(),
                'form': PC_TYPE.get(c.get('PCSystemType'), ''),
                'name': str(c.get('Name', '') or '').strip(),
                'user': user,
            }
            if c.get('PartOfDomain'):
                out['machine']['domain'] = str(c.get('Domain', '') or '').strip()
            else:
                out['machine']['workgroup'] = str(c.get('Workgroup', '') or '').strip()
        # registry fallback when WMI ComputerSystem came back empty
        if not out['machine'].get('model') and REG.get('sys_product'):
            out['machine'].update({
                'manufacturer': out['machine'].get('manufacturer') or REG.get('sys_mfr', ''),
                'model': REG['sys_product'],
                'family': out['machine'].get('family') or REG.get('sys_family', ''),
            })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Physical drives (SSD/HDD model + size) ──
    try:
        for d in W['drives']:
            model = str(d.get('Model', '') or '').strip()
            if not model: continue
            size = int(d.get('Size') or 0)
            bus = str(d.get('InterfaceType', '') or '').strip()
            # infer SSD vs HDD from the model string (Win32 MediaType is vague)
            ml = model.lower()
            kind = 'SSD' if ('ssd' in ml or 'nvme' in ml) else ''
            out['drives'].append({
                'model': model, 'size': size, 'bus': bus, 'kind': kind,
                'status': str(d.get('Status', '') or '').strip(),
            })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # Fold in Get-PhysicalDisk: Windows knows SSD vs HDD and the real bus
    # (Win32_DiskDrive reports NVMe drives as 'SCSI'), and carries SMART
    # health. Matched on the model string, which both classes spell the
    # same way; unmatched entries simply keep what they had.
    try:
        by_name = {}
        for ph in W.get('phys') or []:
            n = str(ph.get('Name', '') or '').strip().lower()
            if n:
                by_name[n] = ph
        for drv in out['drives']:
            ph = by_name.get(drv['model'].lower())
            if not ph:
                continue
            media = str(ph.get('Media', '') or '').strip()
            if media and media.lower() != 'unspecified':
                drv['kind'] = media
            elif not drv['kind']:
                drv['kind'] = 'HDD'
            if ph.get('Bus'):
                drv['bus'] = str(ph['Bus']).strip()
            if ph.get('Health'):
                drv['health'] = str(ph['Health']).strip()
            for src, dst in (('Temp', 'temp'), ('Wear', 'wear'), ('Hours', 'hours')):
                v = ph.get(src)
                if v not in (None, ''):
                    try:
                        drv[dst] = float(v)
                    except (TypeError, ValueError):
                        pass
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        cpu = W['cpu']
        if cpu:
            c = cpu[0]
            out['cpu'] = {
                'name': str(c.get('Name','') or '').strip(),
                'manufacturer': c.get('Manufacturer',''),
                'cores': c.get('NumberOfCores'),
                'threads': c.get('NumberOfLogicalProcessors'),
                'base_mhz': c.get('MaxClockSpeed'),
                'l2_kb': c.get('L2CacheSize'),
                'l3_kb': c.get('L3CacheSize'),
                'socket': c.get('SocketDesignation',''),
                'virt': c.get('VirtualizationFirmwareEnabled'),
            }
        else:
            # WMI unavailable — fall back to the registry + psutil so the CPU
            # section still shows name / core count / clock.
            out['cpu'] = {
                'name': get_cpu_name(),
                'cores': psutil.cpu_count(logical=False),
                'threads': psutil.cpu_count(logical=True),
            }
        try:
            f = psutil.cpu_freq()
            if f:
                out['cpu']['current_mhz'] = int(f.current) or None
                if not out['cpu'].get('base_mhz'):
                    out['cpu']['base_mhz'] = int(f.max) or None
        except Exception as _swallowed: _note('collect_system_info', _swallowed)
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        vm = psutil.virtual_memory()
        sm = psutil.swap_memory()
        out['ram'] = {'total': vm.total, 'used': vm.used, 'free': vm.available,
                      'percent': vm.percent,
                      'swap_total': sm.total, 'swap_used': sm.used}
        mods = W['mem']
        out['ram']['modules'] = [{
            'capacity': int(m.get('Capacity', 0) or 0),
            # ConfiguredClockSpeed is the actual running speed; Speed is rated
            'speed': m.get('ConfiguredClockSpeed') or m.get('Speed'),
            'mfr': str(m.get('Manufacturer','') or '').strip(),
            'part': str(m.get('PartNumber','') or '').strip(),
            'slot': m.get('DeviceLocator',''),
        } for m in mods]
        # memory generation (DDR3/DDR4/DDR5) from SMBIOSMemoryType
        _DDR = {20: 'DDR', 21: 'DDR2', 24: 'DDR3', 26: 'DDR4', 34: 'DDR5',
                22: 'DDR2 FB-DIMM', 25: 'DDR3'}
        if mods:
            out['ram']['type'] = _DDR.get(mods[0].get('SMBIOSMemoryType'), '')
        # slot count + max supported capacity (Win32_PhysicalMemoryArray)
        ma = W['memarray']
        if ma:
            slots = ma[0].get('MemoryDevices')
            if slots: out['ram']['slots'] = int(slots)
            maxcap = ma[0].get('MaxCapacityEx') or ma[0].get('MaxCapacity')
            # MaxCapacity is in KB, MaxCapacityEx in KB too (per WMI docs)
            if maxcap: out['ram']['max_bytes'] = int(maxcap) * 1024
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        gpus = W['gpu']
        for g in gpus:
            name = str(g.get('Name','') or '').strip()
            if not name: continue
            out['gpu'].append({
                'name': name,
                'vram': int(g.get('AdapterRAM') or 0),
                'driver': g.get('DriverVersion'),
                'driver_date': str(g.get('DriverDate','') or '').strip(),
                'processor': str(g.get('VideoProcessor','') or '').strip(),
                'vendor': str(g.get('AdapterCompatibility','') or '').strip(),
                'bpp': g.get('CurrentBitsPerPixel'),
                'res': (g.get('CurrentHorizontalResolution'),
                        g.get('CurrentVerticalResolution')),
                'hz': g.get('CurrentRefreshRate'),
            })
        if not out['gpu']:
            # fallback: registry-based GPU name + VRAM only
            gn = get_gpu_name(); gv = get_total_vram_gb()
            if gn: out['gpu'].append({'name': gn, 'vram': int((gv or 0) * 1073741824)})
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        osinfo = W['os']
        if osinfo:
            o = osinfo[0]
            out['os'] = {
                'name': str(o.get('Caption','') or '').strip(),
                'version': o.get('Version'),
                'build': o.get('BuildNumber'),
                'arch': o.get('OSArchitecture'),
                'installed': str(o.get('InstallDate','') or '').strip(),
                'uptime': _uptime_str(),
            }
            # activation status (SoftwareLicensingProduct.LicenseStatus: 1=activated)
            act = W['activation']
            if act:
                out['os']['activated'] = (act[0].get('LicenseStatus') == 1)
        else:
            # WMI unavailable — fall back to the platform module.
            import platform as _pf
            ver = _pf.version()   # e.g. '10.0.26200'
            out['os'] = {
                'name': f"{_pf.system()} {_pf.release()}".strip(),
                'version': ver,
                'build': ver.split('.')[-1] if ver else '',
                'arch': _pf.machine(),
                'uptime': _uptime_str(),
            }
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        for p in psutil.disk_partitions(all=False):
            try:
                u = psutil.disk_usage(p.mountpoint)
                out['disks'].append({
                    'device': p.device.rstrip('\\'),
                    'fstype': p.fstype,
                    'total': u.total, 'used': u.used, 'free': u.free,
                    'percent': u.percent,
                })
            except Exception as _swallowed: _note('collect_system_info', _swallowed); continue
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        for name, addr_list in addrs.items():
            st = stats.get(name)
            if not st or not st.isup: continue
            ip4 = next((a.address for a in addr_list if a.family.name == 'AF_INET'), None)
            mac = next((a.address for a in addr_list if a.family.name == 'AF_LINK'), None)
            if not ip4 and not mac: continue
            out['net'].append({
                'name': name, 'ip': ip4, 'mac': mac,
                'speed_mbps': st.speed,
            })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # gateway / DNS / public IP for the active connection
    try:
        out['net_info'] = _net_extra()
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Battery (laptops) ──
    try:
        b = psutil.sensors_battery()
        if b is not None:
            secs = b.secsleft
            if secs in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) or secs is None or secs < 0:
                left = ''
            else:
                h, m = divmod(int(secs) // 60, 60)
                left = f'{h}h {m}m'
            out['battery'] = {
                'percent': round(b.percent),
                'plugged': bool(b.power_plugged),
                'left': left,
            }
        # enrich with static WMI details (name / chemistry) when available
        bw = W['battery']
        if bw and out['battery'] is not None:
            CHEM = {1: 'Other', 2: 'Unknown', 3: 'Lead Acid', 4: 'NiCd',
                    5: 'NiMH', 6: 'Li-ion', 7: 'Zinc-air', 8: 'Li-polymer'}
            out.setdefault('battery', {})
            out['battery']['name'] = str(bw[0].get('Name', '') or '').strip()
            out['battery']['chemistry'] = CHEM.get(bw[0].get('Chemistry'), '')
            dv = bw[0].get('DesignVoltage')
            if dv: out['battery']['voltage'] = round(int(dv) / 1000.0, 2)  # mV → V
        # health / capacity / cycles (root/wmi, no admin)
        if out['battery'].get('percent') is not None:
            bh = _battery_health()
            if bh.get('full_mwh'):   out['battery']['full_mwh'] = bh['full_mwh']
            if bh.get('design_mwh'): out['battery']['design_mwh'] = bh['design_mwh']
            if bh.get('design_mwh') and bh.get('full_mwh'):
                out['battery']['health'] = round(bh['full_mwh'] / bh['design_mwh'] * 100)
            if bh.get('cycles'):     out['battery']['cycles'] = bh['cycles']
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Security (Secure Boot + TPM) ──
    try:
        sec = {}
        # Secure Boot state — readable from the registry without admin.
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r'SYSTEM\CurrentControlSet\Control\SecureBoot\State')
            val, _ = winreg.QueryValueEx(k, 'UEFISecureBootEnabled')
            winreg.CloseKey(k)
            sec['secure_boot'] = bool(val)
        except OSError:
            sec['secure_boot'] = None   # unknown (e.g. legacy BIOS boot)
        # Firmware mode: the SecureBoot control key only exists on UEFI systems.
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r'SYSTEM\CurrentControlSet\Control\SecureBoot\State')
            winreg.CloseKey(k)
            sec['firmware'] = 'UEFI'
        except OSError:
            sec['firmware'] = 'Legacy (BIOS)'
        # TPM (may be empty without elevation — then we just omit it)
        tpm = W['tpm']
        if tpm:
            t = tpm[0]
            sec['tpm_present'] = True
            sec['tpm_enabled'] = bool(t.get('IsEnabled_InitialValue'))
            sec['tpm_version'] = str(t.get('SpecVersion', '') or '').split(',')[0].strip()
        # non-admin fallback: the TPM also appears as a PnP device
        if not sec.get('tpm_present'):
            pnp = W.get('tpmpnp') or []
            if pnp:
                nm = str(pnp[0].get('Name', '') or '')
                sec['tpm_present'] = True
                ver = nm.replace('Trusted Platform Module', '').strip()
                if ver: sec['tpm_version'] = ver   # e.g. "2.0"
        out['security'] = sec
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Motherboard ──
    try:
        mb = W['mobo']
        if mb:
            m = mb[0]
            out['mobo'] = {
                'manufacturer': str(m.get('Manufacturer','') or '').strip(),
                'product': str(m.get('Product','') or '').strip(),
                'version': str(m.get('Version','') or '').strip(),
                'serial': str(m.get('SerialNumber','') or '').strip(),
            }
        # registry fallback when WMI BaseBoard came back empty
        if not (out['mobo'].get('product') or out['mobo'].get('manufacturer')) \
                and (REG.get('bb_product') or REG.get('bb_mfr')):
            out['mobo'] = {
                'manufacturer': REG.get('bb_mfr', ''),
                'product': REG.get('bb_product', ''),
                'version': REG.get('bb_version', ''),
                'serial': '',
            }
        bios = W['bios']
        if bios:
            b = bios[0]
            # ReleaseDate is already formatted as yyyy-MM-dd by _wmi_batch
            out['bios'] = {
                'manufacturer': str(b.get('Manufacturer','') or '').strip(),
                'version': str(b.get('SMBIOSBIOSVersion','') or '').strip(),
                'date': str(b.get('ReleaseDate','') or '').strip(),
            }
        # registry fallback for BIOS
        if not out['bios'].get('version') and REG.get('bios_version'):
            out['bios'] = {
                'manufacturer': REG.get('bios_vendor', ''),
                'version': REG.get('bios_version', ''),
                'date': REG.get('bios_date', ''),
            }
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Audio devices ──
    try:
        audios = W['audio']
        for a in audios:
            name = str(a.get('Name','') or '').strip()
            if not name: continue
            out['audio'].append({
                'name': name,
                'manufacturer': str(a.get('Manufacturer','') or '').strip(),
                'status': str(a.get('Status','') or '').strip(),
            })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Monitors (via WmiMonitorID under root/wmi) ──
    try:
        data = W['monitors']
        if data:
            EDID_MFR = {  # 3-letter EDID codes → friendly name
                'AOC':'AOC','ACI':'Asus','AUS':'Asus','ACR':'Acer','AUO':'AU Optronics',
                'BNQ':'BenQ','BOE':'BOE','CMN':'Innolux','DEL':'Dell',
                'GSM':'LG','HPN':'HP','HSD':'HannStar','HWP':'HP',
                'IVM':'Iiyama','LEN':'Lenovo','LGD':'LG Display','MEI':'Panasonic',
                'MSI':'MSI','MTC':'Mitsubishi','NEC':'NEC','PHL':'Philips',
                'SAM':'Samsung','SEC':'Samsung','SHP':'Sharp','SNY':'Sony',
                'VSC':'ViewSonic',
            }
            for m in data:
                def _dec(lst):
                    try:
                        return ''.join(chr(c) for c in lst if isinstance(c, int) and 0 < c < 128).strip()
                    except Exception as _swallowed:
                        _note('collect_system_info._dec', _swallowed)
                        return ''
                mfr_raw = _dec(m.get('ManufacturerName') or [])
                mfr = EDID_MFR.get(mfr_raw, mfr_raw)
                model = _dec(m.get('UserFriendlyName') or [])
                code = _dec(m.get('ProductCodeID') or [])
                year = m.get('YearOfManufacture')
                if not (mfr or model or code): continue
                out['monitors'].append({
                    'manufacturer': mfr, 'model': model,
                    'code': code, 'year': year,
                })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    # ── Optical drives ──
    try:
        opts = W['optical']
        for o in opts:
            name = str(o.get('Name','') or '').strip()
            if not name: continue
            out['optical'].append({
                'name': name,
                'manufacturer': str(o.get('Manufacturer','') or '').strip(),
                'media': str(o.get('MediaType','') or '').strip(),
                'drive': str(o.get('Drive','') or '').strip(),
            })
    except Exception as _swallowed: _note('collect_system_info', _swallowed)
    return out

# ── paths ──────────────────────────────────────────────────────────────
TRANSPARENT = '#010101'
BG = '#0d1117'   # dark widget background (blends with the taskbar)

def _base_dir():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

ICON_DIR = os.path.join(_base_dir(), 'icons')

def _exe_dir():
    """Folder where the .exe (or .py) actually lives — NOT the temp _MEIPASS."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

def _is_onefile():
    """True for the single-file build, which unpacks itself to %TEMP% on
    every start. The installer and Store builds are one-folder builds whose
    files live next to the .exe (in _internal), so nothing can clean them
    away while the app runs."""
    if not getattr(sys, 'frozen', False):
        return False
    mp = os.path.normcase(os.path.abspath(getattr(sys, '_MEIPASS', '') or ''))
    ed = os.path.normcase(_exe_dir())
    return bool(mp) and mp not in (ed, os.path.join(ed, '_internal'))

def _resolve_config_dir():
    """Portable-first config location.

    Prefer a 'config.json' next to the executable so settings travel with the
    app (USB stick / portable folder). If that folder isn't writable (e.g. the
    app was installed under Program Files), fall back to %APPDATA%.
    """
    portable = _exe_dir()
    try:
        testfile = os.path.join(portable, '.write_test')
        with open(testfile, 'w') as f:
            f.write('')
        os.remove(testfile)
        # If a portable config already exists, or the folder is writable & not
        # a protected install dir, use it.
        program_files = (os.environ.get('ProgramFiles', ''), os.environ.get('ProgramFiles(x86)', ''))
        if not any(p and portable.lower().startswith(p.lower()) for p in program_files):
            return portable
    except OSError:
        pass
    return os.path.join(os.environ.get('APPDATA', portable), APP_NAME)

CONFIG_DIR  = _resolve_config_dir()
CONFIG_PATH = os.path.join(CONFIG_DIR, 'config.json')

DEFAULTS = {
    'rename_folder': '',  # last folder used by Bulk rename
    'hotkeys_on': True,   # global shortcuts for the colour picker / always-on-top
    'data_cap_gb': 0,     # monthly data limit in GB (0 = no limit / no warning)
    'hist_range':  '24h', # last selected History range: 1h | 24h | 7d

    'opacity':   0.6,     # 0.4 – 1.0  (lower = more see-through)
    'align':     'left',  # left | center | right
    'free_pos':  False,   # True after dragging — remembers a custom position
    'pos_x':     0,
    'pos_y':     0,
    'locked':    False,   # lock position (ignore drags) to avoid accidents
    'font_scale':'normal',# small | normal | large
    'interval':  1000,    # ms
    'show_cpu':  True,
    'show_ram':  True,
    'show_net':  True,
    'show_gpu':  True,    # GPU utilization %
    'show_weather': True,  # weather (Open-Meteo)
    'show_disk': False,   # disk read/write speed
    'show_batt': False,   # battery % (laptops)
    'show_wifi': False,   # Wi-Fi signal % (v2.15)
    'conn_monitor': True, # ping 1.1.1.1 every 3 s for packet loss / outages (v2.15)
    'conn_notice_seen': False, # one-time card explaining the ping monitor
    'cpu_freq':  False,   # (inline mode only) CPU clock speed next to CPU %
    'ram_gb':    False,   # (inline mode only) RAM used in GB next to RAM %
    'weather_unit': 'C',  # C | F | K
    'weather_city': '',   # '' = auto-locate via IP
    'orientation': 'horizontal',  # horizontal | vertical
    'stacked':   True,    # label on top, value below (like the net rows)
    'transparent_bg': True,   # fully transparent background (chroma-key) + click-through
    'glass_clear_migrated': False,  # one-time: glass starts transparent (v2.16)
    'follow_taskbar': True,  # always hide when taskbar hides (fullscreen apps)
    'on_taskbar': True,      # sit ON the taskbar band (vs floating just above it)
    'net_unit':  'bits',     # bits (Mbps) | bytes (MB/s)
    'language':  None,       # None = auto-detect from Windows
    'theme':     'default',  # see THEMES
    'sparklines':False,      # mini history graphs
    'disks':     [],         # drive letters to show space % for, e.g. ['C:']
    'tooltips':  True,       # hover a metric -> details popup
    'bar_labels': 'icon',    # bar metric marker: 'icon' (glyph) or 'text' (CPU/RAM/…)
    'bar_style': 'glass',    # bar look: 'glass' (pill + sparklines) or 'classic'
    'tools_layout': 'list',  # Tools tab view: 'list' or 'grid' (responsive tiles)
    'tools_favorites': [],   # Tools tab: starred tool keys, pinned on top
    'sys_view': 'summary',   # System tab view: 'summary' (Speccy-like) or 'advanced'
    'check_updates': True,   # check GitHub for a newer release on launch
    'last_update_check': 0,  # epoch seconds of the last check (throttle)
    # ── earthquakes (v2.6) ──
    # ── power consumption (v2.7) ──
    'show_power': False,     # show estimated CPU+GPU power on the bar
    'power_unit': 'W',       # only 'W' for now (kW reserved for future)
    # ── customize: cell ordering ──
    'cell_order': None,      # None = use DEFAULT_CELL_ORDER; else list of ids
    'critical_last': True,   # always force the quake alert cell to the end
    'single_row_mode': 'percent',  # when stacked is OFF: 'percent' | 'detail'
    # ── performance alerts (v2.17): Windows toast on sustained CPU/RAM load
    # or low battery, via the tray icon — reaches the user even when a
    # shell surface (Start, Search, …) is covering the bar itself ──
    'perf_alerts_on': False,
}

# Color themes — 'accent' tints icons-divider, 'val' is the calm value color
THEMES = {
    'default': {'val':'#ffffff', 'accent':'#2d333b', 'spark':'#3fb950'},
    'ocean':   {'val':'#cde9ff', 'accent':'#1f6feb', 'spark':'#58a6ff'},
    'matrix':  {'val':'#b9ffb9', 'accent':'#1a4d1a', 'spark':'#3fb950'},
    'amber':   {'val':'#ffe6b3', 'accent':'#5a3d00', 'spark':'#ffa657'},
    'mono':    {'val':'#e6e6e6', 'accent':'#444444', 'spark':'#aaaaaa'},
    # ── gaming ──
    'neon':    {'val':'#39ff14', 'accent':'#0f5c0a', 'spark':'#39ff14'},   # neon green
    'cyber':   {'val':'#00fff7', 'accent':'#ff007c', 'spark':'#ff007c'},   # cyberpunk cyan/magenta
    'inferno': {'val':'#ff6a00', 'accent':'#7a1500', 'spark':'#ff2d00'},   # fire
    'plasma':  {'val':'#c46bff', 'accent':'#5b1a8a', 'spark':'#e000ff'},   # purple plasma
    'rgb':     {'val':'#ff0000', 'accent':'#ff0000', 'spark':'#ff0000'},   # animated (handled live)
}
GAMING_THEMES = ('neon', 'cyber', 'inferno', 'plasma', 'rgb')

def hsv_to_hex(h, s=1.0, v=1.0):
    """h in [0,1) -> #rrggbb"""
    i = int(h * 6) % 6
    f = h * 6 - int(h * 6)
    p = v * (1 - s); q = v * (1 - f * s); t = v * (1 - (1 - f) * s)
    r, g, b = [(v, t, p), (q, v, p), (p, v, t),
               (p, q, v), (t, p, v), (v, p, q)][i]
    return f'#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}'

def load_config():
    cfg = dict(DEFAULTS)
    try:
        # utf-8-sig tolerates a BOM if the file was saved with one
        with open(CONFIG_PATH, 'r', encoding='utf-8-sig') as f:
            data = json.load(f)
        # A half-written or hand-edited file can still be *valid* JSON that
        # isn't an object ("null", a list, a number). cfg.update() would raise
        # on those and the app would refuse to start, so fall back to defaults.
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    # One-time migration (v2.16): existing configs may carry
    # transparent_bg=False / opacity=1.0 from the old opacity menu, which
    # made the new glass bar come up with a dark box. Glass starts
    # transparent after the update; the setting still toggles it back.
    if not cfg.get('glass_clear_migrated'):
        cfg['glass_clear_migrated'] = True
        if cfg.get('bar_style', 'glass') == 'glass':
            cfg['transparent_bg'] = True
        save_config(cfg)
    return cfg

def save_config(cfg):
    # Written via a temp file + os.replace: settings are the one thing the user
    # would really miss, and an in-place write interrupted by a crash or power
    # cut leaves a truncated file that silently resets everything to defaults.
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = CONFIG_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CONFIG_PATH)
    except OSError:
        try: os.remove(CONFIG_PATH + '.tmp')
        except OSError: pass

# ── Startup (registry Run key) ─────────────────────────────────────────
REG_KEY  = r'Software\Microsoft\Windows\CurrentVersion\Run'
REG_NAME = 'PulseDeck'
STARTUP_TASK_ID = 'PulseBarStartup'   # must match AppxManifest.xml (Store package identity)

def _is_msix():
    """True if we are running inside the MSIX (Store) container.
    The container exposes its full package name via the GetCurrentPackageFullName
    Win32 API; outside a package it returns APPMODEL_ERROR_NO_PACKAGE (15700)."""
    try:
        kernel32 = ctypes.windll.kernel32
        length = ctypes.c_uint32(0)
        rc = kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc != 15700   # any value except NO_PACKAGE means we're packaged
    except Exception as _swallowed:
        _note('_is_msix', _swallowed)
        return False

def _real_path(path):
    """The on-disk location of a file we wrote under AppData.

    Inside the Store container, writes to %APPDATA% / %LOCALAPPDATA% land in
    %LOCALAPPDATA%\\Packages\\<family>\\LocalCache\\Roaming|Local. Only we see
    the redirected view; Explorer, a browser or Notepad opened for the user
    run outside it and are handed a path that doesn't exist for them. Outside
    the Store build (or if the mapping can't be made) the path comes back
    unchanged."""
    try:
        if not path or not _is_msix():
            return path
        k32 = ctypes.windll.kernel32
        n = ctypes.c_uint32(0)
        k32.GetCurrentPackageFamilyName(ctypes.byref(n), None)
        buf = ctypes.create_unicode_buffer(n.value or 1)
        if k32.GetCurrentPackageFamilyName(ctypes.byref(n), buf) != 0:
            return path
        local = os.environ.get('LOCALAPPDATA', '')
        cache = os.path.join(local, 'Packages', buf.value, 'LocalCache')
        full = os.path.abspath(path)
        for env, sub in (('APPDATA', 'Roaming'), ('LOCALAPPDATA', 'Local')):
            base = os.environ.get(env, '')
            if base and os.path.normcase(full).startswith(os.path.normcase(base) + os.sep):
                cand = os.path.join(cache, sub, os.path.relpath(full, base))
                if os.path.exists(cand):
                    return cand
    except Exception as _swallowed:
        _note('_real_path', _swallowed)
    return path

def _startup_cmd():
    """The Run-key command that should launch THIS exe/script from its current
    location. Recomputed every launch so a moved portable .exe stays correct."""
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}"'
    script = os.path.abspath(__file__)
    pythonw = sys.executable.replace('python.exe', 'pythonw.exe')
    return f'"{pythonw}" "{script}"'

# ── MSIX StartupTask backend ──────────────────────────────────────────
# In the Store/MSIX container, the HKCU\...\Run registry key is virtualised
# and ignored by the shell at logon. The supported path is the
# desktop:Extension/startupTask declared in AppxManifest.xml. The manifest
# defaults to Enabled="true", so out-of-the-box the app runs at logon.
# Users manage startup the canonical Windows way: Settings -> Apps -> Startup.
# When the user clicks the startup item in our tray menu under MSIX we just
# open that page (the same pattern most Store apps use).

def _open_startup_settings():
    """Open Settings -> Apps -> Startup. MSIX-mode counterpart of toggling
    the Run-key. Works on Windows 10 1803+."""
    try:
        os.startfile('ms-settings:startupapps')
    except Exception as _swallowed:
        _note('_open_startup_settings', _swallowed)

def is_startup_enabled():
    # In MSIX mode startup is managed by Windows Settings, so we report False
    # here (the tray item below becomes an "Open settings..." link instead of
    # a checkbox). Outside MSIX, read the Run-key as before.
    if _is_msix():
        return False
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY, 0, winreg.KEY_READ)
        winreg.QueryValueEx(k, REG_NAME)
        winreg.CloseKey(k)
        return True
    except FileNotFoundError:
        return False

def set_startup(enable: bool):
    # In MSIX mode hand the user to Windows Settings; outside MSIX flip the
    # Run-key in the registry.
    if _is_msix():
        _open_startup_settings()
        return
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY, 0, winreg.KEY_SET_VALUE)
    if enable:
        winreg.SetValueEx(k, REG_NAME, 0, winreg.REG_SZ, _startup_cmd())
    else:
        try:
            winreg.DeleteValue(k, REG_NAME)
        except FileNotFoundError:
            pass
    winreg.CloseKey(k)

def sync_startup():
    """Self-heal the registry Run-key entry for the non-Store build: if it is
    enabled but points to an old path (e.g. the portable .exe was moved),
    rewrite it. No-op inside the MSIX container (StartupTask manages itself)."""
    if _is_msix():
        return
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY, 0, winreg.KEY_READ)
        try:
            current, _ = winreg.QueryValueEx(k, REG_NAME)
        finally:
            winreg.CloseKey(k)
    except FileNotFoundError:
        return   # auto-start is off — nothing to heal
    if current == _startup_cmd():
        return
    # Only take the entry over when what it starts is gone. Running a second
    # copy (a portable exe tried from Downloads next to the installed one)
    # used to hijack it, and the entry then died with that copy.
    m = re.match(r'\s*"([^"]+)"|\s*(\S+)', current or '')
    target = (m.group(1) or m.group(2)) if m else ''
    if target and os.path.exists(os.path.expandvars(target)):
        # pythonw.exe for a script copy: check the script too
        script = re.findall(r'"([^"]+\.pyw?)"', current or '')
        if not script or os.path.exists(script[-1]):
            return
    try:
        set_startup(True)
    except Exception as _swallowed:
        _note('sync_startup', _swallowed)

# ── Tools: safe shortcuts to built-in Windows utilities (v2.8) ─────────
# Every entry just *opens* a tool Windows already ships — PulseDeck never
# changes a setting on its own. The three "action" items (flush DNS, clear
# Temp, empty Recycle Bin) are the only ones that do something, are 100%
# reversible-safe, and always ask for confirmation first. This keeps the
# feature fully Microsoft-Store compliant inside the MSIX sandbox.

# ── Absolute paths for external executables (audit 2026-12-16, H1) ────
# Bare program names are resolved through the current directory and PATH,
# so a planted powershell.exe / nvidia-smi.exe next to a portable copy (or
# in a PATH folder) would run with the user's rights, some of them
# automatically on every poll tick. Every external executable PulseDeck
# launches is therefore resolved to an absolute path under the Windows
# directory (or, for nvidia-smi, a known driver location) — never by name.
def _powershell_exe():
    return _sys32(r'WindowsPowerShell\v1.0\powershell.exe')

def _explorer_exe():
    return os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'explorer.exe')

_NVSMI_PATH = ...   # ... = not searched yet, None = not found, str = path

def _nvidia_smi_exe():
    """Absolute path to nvidia-smi.exe, or None if it is not installed.

    Only known driver locations are searched (System32, where current
    drivers put it, and the legacy NVSMI folder under Program Files);
    the bare name is never handed to Windows. Result is cached."""
    global _NVSMI_PATH
    if _NVSMI_PATH is not ...:
        return _NVSMI_PATH
    candidates = [_sys32('nvidia-smi.exe')]
    for var in ('ProgramFiles', 'ProgramFiles(x86)'):
        base = os.environ.get(var)
        if base:
            candidates.append(os.path.join(
                base, r'NVIDIA Corporation\NVSMI\nvidia-smi.exe'))
    _NVSMI_PATH = next((p for p in candidates if os.path.isfile(p)), None)
    return _NVSMI_PATH

# ── LibreHardwareMonitor DLL integrity (audit 2026-12-16, H2) ─────────
# SHA-256 of every DLL shipped in lhm/, copied from lhm/SHA256SUMS.txt
# (recorded 2026-12-12 against the DLLs shipped with PulseDeck 2.15.0).
# The list lives IN THE CODE on purpose: reading the sums file from the
# same folder would let whoever replaced a DLL replace the sums too.
_LHM_SHA256 = {
    'HidSharp.dll': 'd86690efde30ea9179f669320f39148853793b743a98b531afeaf30598e22f54',
    'LibreHardwareMonitorLib.dll': '6ebc194316536ba61af5be24508ad9fcbb2ecc685e716c12e787c79530f66bf0',
    'System.Buffers.dll': '2d78d770c9cb997199154ae8c018b9f1d1efbc86729f7264dde6dbad2a12cac3',
    'System.Memory.dll': 'd5e8e4866f9cfa66f7765660f84b210198893e55335487afe5ebda342c0e913d',
    'System.Numerics.Vectors.dll': '20c2fa81b8c70d651099d762954f285fd4f942e63b2d7217c145dab8d4b2f4c9',
    'System.Runtime.CompilerServices.Unsafe.dll': '08cbd7278b66f1e68425a82d4b97181a4130d93e3dd91831407aba7212ccdacf',
    'System.Threading.Tasks.Extensions.dll': 'af4e13ef418fd89b432de20cd1dfb7fa10a7179c8dd049c9856316e50c5949ca',
}

def _verify_lhm_dlls(lhm_dir):
    """True only if every known DLL in `lhm_dir` matches its embedded
    SHA-256. Missing folder/file or any mismatch -> False (caller must
    not load anything); the reason is written to the diagnostics log."""
    import hashlib
    try:
        for name, want in _LHM_SHA256.items():
            path = os.path.join(lhm_dir, name)
            if not os.path.isfile(path):
                _log(f'lhm: {name} missing in {lhm_dir} - hardware sensors disabled')
                return False
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            if h.hexdigest() != want:
                _log(f'lhm: SHA-256 mismatch for {name} - hardware sensors disabled')
                return False
        return True
    except Exception as exc:
        try:
            _log(f'lhm: DLL verification failed ({type(exc).__name__}: {exc})'
                 ' - hardware sensors disabled')
        except Exception:
            pass
        return False

def _sys32(name):
    return os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'System32', name)

def _silent_startupinfo():
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    return si

def launch_tool(action):
    """Open a built-in Windows tool. `action` is (kind, target).
    settings/protocol URIs go through os.startfile; classic tools launch from
    System32 so the MSIX sandbox can't redirect the path. Returns True on
    success. Read-only: opens the tool, changes nothing."""
    kind, target = action
    try:
        if kind in ('settings', 'shell'):
            os.startfile(os.path.expandvars(target))
        elif kind == 'exe':
            subprocess.Popen([_sys32(target[0])] + list(target[1:]))
        elif kind == 'win':   # executable in the Windows dir, e.g. regedit.exe
            win = os.environ.get('WINDIR', r'C:\Windows')
            subprocess.Popen([os.path.join(win, target[0])] + list(target[1:]))
        elif kind == 'applet':
            subprocess.Popen([_sys32('control.exe'), target])
        elif kind == 'msc':
            subprocess.Popen([_sys32('mmc.exe'), _sys32(target)])
        else:
            return False
        return True
    except Exception:
        try:
            os.startfile(target if isinstance(target, str) else target[0])
            return True
        except Exception as _swallowed:
            _note('launch_tool', _swallowed)
            return False

def _dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try: total += os.path.getsize(os.path.join(root, f))
            except Exception as _swallowed: _note('_dir_size', _swallowed)
    return total

def action_flush_dns():
    """ipconfig /flushdns — harmless, no admin needed."""
    try:
        subprocess.run([_sys32('ipconfig.exe'), '/flushdns'],
                       startupinfo=_silent_startupinfo(), timeout=10,
                       capture_output=True)
        return True
    except Exception as _swallowed:
        _note('action_flush_dns', _swallowed)
        return False

def _dir_in_use(path):
    """True if a running program has an .exe/.dll/.pyd from `path` loaded.

    A loaded module is mapped, not held open, so it doesn't stop the folder
    from being renamed (tested) - but Windows does refuse to open a mapped
    image for writing. Opening with 'r+b' and closing changes nothing."""
    for root, _dirs, files in os.walk(path):
        for fn in files:
            if fn[-4:].lower() in ('.dll', '.pyd', '.exe'):
                try:
                    with open(os.path.join(root, fn), 'r+b'):
                        pass
                except PermissionError:
                    return True
                except OSError:
                    pass
    return False

def action_clear_temp():
    """Delete what we can from %TEMP%; locked/in-use files are skipped.
    Returns bytes freed. Same scope as Disk Cleanup's temp pass."""
    import shutil
    base = os.environ.get('TEMP') or os.environ.get('TMP')
    if not base or not os.path.isdir(base):
        return 0
    freed = 0
    own = os.path.normcase(os.path.abspath(getattr(sys, '_MEIPASS', '') or ''))
    for name in os.listdir(base):
        p = os.path.join(base, name)
        try:
            if os.path.isfile(p) or os.path.islink(p):
                sz = os.path.getsize(p); os.remove(p); freed += sz
            elif os.path.isdir(p):
                # A folder a running program works from (a PyInstaller app's
                # _MEI… dir - including our own - an installer's staging
                # folder) must go whole or not at all: rmtree(ignore_errors)
                # skips only the files that are locked, so it used to delete
                # the icons and not-yet-imported modules out from under the
                # running app and leave it broken.
                if os.path.normcase(os.path.abspath(p)) == own or _dir_in_use(p):
                    continue
                # Windows refuses to rename a folder while a file inside it
                # is open, so the rename both catches what _dir_in_use can't
                # see and leaves a copy no one can reopen mid-delete.
                tmp = p + '.pulsedeck-del'
                try:
                    os.rename(p, tmp)
                except OSError:
                    continue
                sz = _dir_size(tmp); shutil.rmtree(tmp, ignore_errors=True); freed += sz
        except Exception as _swallowed:
            _note('action_clear_temp', _swallowed)
            pass   # in use → leave it
    return freed

def action_empty_recyclebin():
    """SHEmptyRecycleBin on all drives, no extra prompts/sound."""
    try:
        SHERB_NOCONFIRMATION = 0x1; SHERB_NOPROGRESSUI = 0x2; SHERB_NOSOUND = 0x4
        ctypes.windll.shell32.SHEmptyRecycleBinW(
            None, None,
            SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND)
        return True
    except Exception as _swallowed:
        _note('action_empty_recyclebin', _swallowed)
        return False

def scan_temp():
    """(bytes, files) a Clear Temp pass would roughly free, deleting
    nothing. Mirrors action_clear_temp's scope: our own _MEIPASS folder and
    folders a running program works from are left out entirely; individual
    locked files still count, so this is an estimate, not a promise.
    Returns None when there is no %TEMP% to scan. Runs on a worker thread."""
    base = os.environ.get('TEMP') or os.environ.get('TMP')
    if not base or not os.path.isdir(base):
        return None
    total = 0; count = 0
    own = os.path.normcase(os.path.abspath(getattr(sys, '_MEIPASS', '') or ''))
    try:
        names = os.listdir(base)
    except Exception as _swallowed:
        _note('scan_temp', _swallowed)
        return None
    for name in names:
        p = os.path.join(base, name)
        try:
            if os.path.isfile(p) or os.path.islink(p):
                total += os.path.getsize(p); count += 1
            elif os.path.isdir(p):
                if os.path.normcase(os.path.abspath(p)) == own or _dir_in_use(p):
                    continue
                for root, _dirs, files in os.walk(p):
                    for f in files:
                        try:
                            total += os.path.getsize(os.path.join(root, f))
                            count += 1
                        except Exception:
                            pass
        except Exception:
            pass   # vanished / no access mid-scan: just leave it out
    return total, count

def scan_recyclebin():
    """(bytes, items) in the Recycle Bin on all drives via
    SHQueryRecycleBinW, or None if the query fails (the confirm dialog
    then just shows '—' and works as before)."""
    try:
        class SHQUERYRBINFO(ctypes.Structure):
            _fields_ = [('cbSize', ctypes.c_ulong),
                        ('i64Size', ctypes.c_longlong),
                        ('i64NumItems', ctypes.c_longlong)]
        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(info)
        hr = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
        if hr != 0:                      # not S_OK
            return None
        return int(info.i64Size), int(info.i64NumItems)
    except Exception as _swallowed:
        _note('scan_recyclebin', _swallowed)
        return None

def _fmt_count(n, lang):
    """File count with a thousands separator in the UI language's style."""
    sep = {'en': ',', 'fr': ' ', 'ru': ' '}.get(lang, '.')
    return f'{int(n):,}'.replace(',', sep)

def _lnk_target_path(lnk_path):
    """Best-effort .lnk shortcut target extraction, stdlib-only (no pywin32).

    Parses the documented MS-SHLLINK binary format just far enough to read
    the LinkInfo → LocalBasePath string. Returns None (not a failure — most
    shortcuts still work fine) for variants this doesn't cover: shortcuts
    that only carry a shell-namespace ID list (no local path), or that
    target a UNC/network path via CommonNetworkRelativeLink."""
    try:
        with open(lnk_path, 'rb') as f:
            data = f.read()
        if len(data) < 76 or data[:4] != b'\x4c\x00\x00\x00':
            return None
        flags = int.from_bytes(data[20:24], 'little')
        pos = 76
        if flags & 0x01:                       # HasLinkTargetIDList
            id_list_size = int.from_bytes(data[pos:pos + 2], 'little')
            pos += 2 + id_list_size
        if flags & 0x02:                       # HasLinkInfo
            info_size = int.from_bytes(data[pos:pos + 4], 'little')
            info = data[pos:pos + info_size]
            info_flags = int.from_bytes(info[8:12], 'little')
            if info_flags & 0x01:              # VolumeIDAndLocalBasePath
                base_off = int.from_bytes(info[16:20], 'little')
                end = info.find(b'\x00', base_off)
                if end > base_off:
                    return info[base_off:end].decode('mbcs', errors='replace')
        return None
    except Exception as _swallowed:
        _note('_lnk_target_path', _swallowed)
        return None

def _startup_exe_from_cmd(cmd):
    """Best-effort: pull the leading executable path out of a Run-key
    command line. Handles a quoted path directly; for unquoted commands it
    can't tell a space-in-path from the start of the arguments (both are
    legal), so it joins tokens progressively and takes the longest prefix
    that exists on disk (e.g. `C:\\Program Files\\Foo\\bar.exe -x` →
    `C:\\Program Files\\Foo\\bar.exe`, not `C:\\Program`)."""
    cmd = (cmd or '').strip()
    if not cmd:
        return None
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else None
    parts = cmd.split(' ')
    best = parts[0]
    for i in range(len(parts)):
        cand = ' '.join(parts[:i + 1])
        if os.path.exists(os.path.expandvars(cand)):
            best = cand
    return best

def _startup_reg_items(hive, subkey, wow_flag, source_label, editable):
    items = []
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | wow_flag) as k:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                if not isinstance(value, str):
                    continue
                exe = _startup_exe_from_cmd(value)
                items.append({
                    'name': name, 'source': source_label, 'command': value,
                    'exists': os.path.exists(os.path.expandvars(exe)) if exe else None,
                    'editable': editable, 'key': ('reg', hive, subkey, name),
                })
    except Exception as _swallowed:
        _note('_startup_reg_items', _swallowed)
    return items

def _startup_folder_items(folder, source_label, editable):
    items = []
    try:
        for fn in os.listdir(folder):
            if fn.lower() == 'desktop.ini':
                continue
            full = os.path.join(folder, fn)
            if not os.path.isfile(full):
                continue
            target = _lnk_target_path(full) if fn.lower().endswith('.lnk') else full
            items.append({
                'name': os.path.splitext(fn)[0], 'source': source_label,
                'command': target or full,
                'exists': os.path.exists(target) if target else True,
                'editable': editable, 'key': ('file', full),
            })
    except Exception as _swallowed:
        _note('_startup_folder_items', _swallowed)
    return items

def collect_startup_items():
    """Enumerate boot-time auto-start entries: Run keys (HKCU + HKLM, both
    64/32-bit views) and Startup folders (per-user + all-users). Enumerating
    is read-only and needs no admin; only HKLM/common-folder entries need
    admin to actually remove."""
    items = []
    items += _startup_reg_items(winreg.HKEY_CURRENT_USER,
        r'Software\Microsoft\Windows\CurrentVersion\Run', 0, 'HKCU', True)
    items += _startup_reg_items(winreg.HKEY_LOCAL_MACHINE,
        r'Software\Microsoft\Windows\CurrentVersion\Run',
        winreg.KEY_WOW64_64KEY, 'HKLM', False)
    items += _startup_reg_items(winreg.HKEY_LOCAL_MACHINE,
        r'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run',
        winreg.KEY_WOW64_32KEY, 'HKLM32', False)
    try:
        user_startup = os.path.join(
            os.environ.get('APPDATA', ''),
            r'Microsoft\Windows\Start Menu\Programs\Startup')
        items += _startup_folder_items(user_startup, 'folder', True)
    except Exception as _swallowed:
        _note('collect_startup_items', _swallowed)
    try:
        common_startup = os.path.join(
            os.environ.get('ProgramData', ''),
            r'Microsoft\Windows\Start Menu\Programs\Startup')
        items += _startup_folder_items(common_startup, 'common', False)
    except Exception as _swallowed:
        _note('collect_startup_items', _swallowed)
    # Inside the MSIX container HKCU writes and AppData file deletes are
    # copy-on-write virtualized: a "remove" would only mask the entry in our
    # private view while Windows keeps launching the app at logon. Show the
    # list read-only there instead of offering a button that silently no-ops
    # (same rationale as hiding the classic context-menu tool in MSIX).
    if _is_msix():
        for it in items:
            it['editable'] = False
    return items

def action_remove_startup_item(key):
    """Remove one startup entry. HKCU / per-user-folder entries (editable)
    need no admin; HKLM / common-folder entries will simply fail here —
    surfaced to the user as 'needs admin' rather than force-prompting UAC."""
    try:
        if key[0] == 'reg':
            _, hive, subkey, name = key
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
            return True
        elif key[0] == 'file':
            os.remove(key[1])
            return True
    except Exception as _swallowed:
        _note('action_remove_startup_item', _swallowed)
        return False
    return False

def action_reset_gpu_driver():
    """Send Win + Ctrl + Shift + B — the Windows shortcut to reset the
    display driver. Briefly blacks the screen and beeps; the desktop redraws
    a moment later. Safe (no apps/data lost) and built into Windows."""
    try:
        u = ctypes.windll.user32
        KEYEVENTF_KEYUP = 0x0002
        VK_LWIN, VK_CTRL, VK_SHIFT, VK_B = 0x5B, 0x11, 0x10, 0x42
        for k in (VK_LWIN, VK_CTRL, VK_SHIFT, VK_B):
            u.keybd_event(k, 0, 0, 0)
        for k in (VK_B, VK_SHIFT, VK_CTRL, VK_LWIN):
            u.keybd_event(k, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception as _swallowed:
        _note('action_reset_gpu_driver', _swallowed)
        return False

def action_lock_screen():
    """Lock the workstation (same as Win+L)."""
    try:
        ctypes.windll.user32.LockWorkStation()
        return True
    except Exception as _swallowed:
        _note('action_lock_screen', _swallowed)
        return False

# ── Keep Awake (PowerToys "Awake"-style) ───────────────────────────────
_AWAKE_ON = False

def action_toggle_awake():
    """Toggle keep-awake: while on, the PC won't sleep and the display stays
    on (SetThreadExecutionState with ES_CONTINUOUS). Thread-affine, so it must
    always be called from the Tk main thread — which _run_tool guarantees.
    The state clears automatically when the process exits. Returns the new
    state, or None on failure."""
    global _AWAKE_ON
    ES_CONTINUOUS       = 0x80000000
    ES_SYSTEM_REQUIRED  = 0x00000001
    ES_DISPLAY_REQUIRED = 0x00000002
    try:
        if _AWAKE_ON:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            _AWAKE_ON = False
        else:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
            _AWAKE_ON = True
        return _AWAKE_ON
    except Exception as _swallowed:
        _note('action_toggle_awake', _swallowed)
        return None

# ── Dark/Light theme toggle (PowerToys "Light Switch"-style) ───────────
_THEME_KEY = r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'

def is_light_theme():
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY)
        v, _ = winreg.QueryValueEx(k, 'AppsUseLightTheme')
        winreg.CloseKey(k)
        return bool(v)
    except OSError:
        return True

def action_toggle_theme():
    """Flip Windows between dark and light mode (apps + shell together) and
    broadcast ImmersiveColorSet so running apps repaint immediately. HKCU
    only, no admin. Hidden in the MSIX build (registry write virtualization
    would keep the change invisible to the rest of the system). Returns True
    if now light, False if now dark, None on failure."""
    try:
        new = 0 if is_light_theme() else 1
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY, 0,
                           winreg.KEY_SET_VALUE)
        winreg.SetValueEx(k, 'AppsUseLightTheme', 0, winreg.REG_DWORD, new)
        winreg.SetValueEx(k, 'SystemUsesLightTheme', 0, winreg.REG_DWORD, new)
        winreg.CloseKey(k)
        try:
            HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001A, 0x0002
            res = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(
                HWND_BROADCAST, WM_SETTINGCHANGE, 0, 'ImmersiveColorSet',
                SMTO_ABORTIFHUNG, 2000, ctypes.byref(res))
        except Exception as _swallowed:
            _note('action_toggle_theme', _swallowed)
        return bool(new)
    except Exception as _swallowed:
        _note('action_toggle_theme', _swallowed)
        return None

def action_restart_explorer():
    """Kill and relaunch explorer.exe — refreshes the taskbar/desktop without
    a reboot. Useful when icons stop responding."""
    try:
        subprocess.run([_sys32('taskkill.exe'), '/F', '/IM', 'explorer.exe'],
                       startupinfo=_silent_startupinfo(), timeout=10,
                       capture_output=True)
        # Let the shell fully tear down so the relaunch reads registry changes
        # (e.g. the classic context-menu CLSID — a too-short wait raced Windows'
        # own auto-restart and the tweak didn't apply). Then start explorer only
        # if it hasn't come back on its own — a bare explorer.exe while the shell
        # is already running would just open a stray File Explorer window.
        time.sleep(2.0)
        try:
            tl = subprocess.run([_sys32('tasklist.exe'), '/FI', 'IMAGENAME eq explorer.exe'],
                                startupinfo=_silent_startupinfo(), timeout=8,
                                capture_output=True, text=True)
            running = 'explorer.exe' in (tl.stdout or '').lower()
        except Exception:
            running = False
        if not running:
            try:
                subprocess.Popen([os.path.join(os.environ.get('WINDIR', r'C:\Windows'),
                                                'explorer.exe')])
            except Exception:
                try: os.startfile(_explorer_exe())
                except Exception as _swallowed: _note('action_restart_explorer', _swallowed)
        return True
    except Exception as _swallowed:
        _note('action_restart_explorer', _swallowed)
        return False

# The shell CLSID that, when given an empty InprocServer32 default value,
# restores the classic (Windows 10) right-click context menu on Windows 11.
_CTX_CLSID = (r'Software\Classes\CLSID'
              r'\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}')

def is_classic_context():
    """True if the classic (Windows 10) right-click menu is currently on."""
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                           _CTX_CLSID + r'\InprocServer32')
        winreg.CloseKey(k)
        return True
    except OSError:
        return False

def action_classic_context(enable):
    """Toggle the Windows 11 classic right-click menu (per-user, no admin).

    Shells out to reg.exe rather than the winreg module — confirmed more
    reliable in practice (winreg's CreateKey/SetValueEx produced a key that
    Explorer sometimes ignored; `reg add ... /f /ve` never did). Enabling
    creates CLSID\\…\\InprocServer32 with an empty default value; disabling
    deletes the CLSID key so Windows 11's own menu returns. Explorer is
    restarted so the change takes effect right away."""
    try:
        si = _silent_startupinfo()
        if enable:
            subprocess.run([_sys32('reg.exe'), 'add',
                            'HKCU\\' + _CTX_CLSID + '\\InprocServer32',
                            '/f', '/ve'],
                           startupinfo=si, timeout=8, capture_output=True)
        else:
            subprocess.run([_sys32('reg.exe'), 'delete', 'HKCU\\' + _CTX_CLSID, '/f'],
                           startupinfo=si, timeout=8, capture_output=True)
        action_restart_explorer()
        return True
    except Exception as _swallowed:
        _note('action_classic_context', _swallowed)
        return False

def action_hibernate():
    """Put the PC into hibernation. Falls back gracefully if hibernation is
    disabled in power settings."""
    try:
        ctypes.windll.powrprof.SetSuspendState(True, False, False)
        return True
    except Exception as _swallowed:
        _note('action_hibernate', _swallowed)
        return False

# catalog: (category_key, icon, [(tool_key, icon, (kind, target)), ...])
TOOLS_CATALOG = [
    ('cat_cleanup', '🧹', [
        ('t_diskusage', '🔍', ('action', 'disk_usage')),
        ('t_diskcleanup', '🧼', ('exe', ['cleanmgr.exe'])),
        ('t_storage', '🗃️', ('settings', 'ms-settings:storagesense')),
        ('t_optimize', '🏁', ('exe', ['dfrgui.exe'])),
        ('t_apps', '📦', ('settings', 'ms-settings:appsfeatures')),
        ('t_tempfolder', '📁', ('shell', '%TEMP%')),
        ('t_cleartemp', '🧽', ('action', 'clear_temp')),
        ('t_recyclebin', '♻️', ('action', 'empty_recyclebin')),
    ]),
    ('cat_diag', '🩺', [
        ('t_ramcheck', '🧪', ('exe', ['mdsched.exe'])),
        ('t_taskmgr', '📋', ('exe', ['taskmgr.exe'])),
        ('t_resmon', '📉', ('exe', ['resmon.exe'])),
        ('t_msinfo', 'ℹ️', ('exe', ['msinfo32.exe'])),
        ('t_reliability', '📊', ('exe', ['perfmon.exe', '/rel'])),
        ('t_dxdiag', '🎮', ('exe', ['dxdiag.exe'])),
        ('t_batthealth', '🔋', ('action', 'battery_health')),
        ('t_gpureset', '🔄', ('action', 'reset_gpu')),
    ]),
    ('cat_perf', '🚀', [
        ('t_power', '⚡', ('applet', 'powercfg.cpl')),
        ('t_awake', '☕', ('action', 'toggle_awake')),
        ('t_startup', '🌅', ('settings', 'ms-settings:startupapps')),
        ('t_startuplist', '📑', ('action', 'startup_list')),
        ('t_visualfx', '🎆', ('exe', ['SystemPropertiesPerformance.exe'])),
        ('t_graphics', '📺', ('settings', 'ms-settings:display-advancedgraphics')),
        ('t_explorer', '🗂️', ('action', 'restart_explorer')),
        ('t_hibernate', '🌙', ('action', 'hibernate')),
    ]),
    ('cat_utils', '🪛', [
        ('t_colorpicker', '🖍️', ('action', 'color_picker')),
        ('t_alwaysontop', '📌', ('action', 'always_on_top')),
        ('t_rename', '✏️', ('action', 'bulk_rename')),
        ('t_hash', '🔐', ('action', 'hash_check')),
        ('t_qr', '📱', ('action', 'qr_gen')),
        ('t_password', '🔑', ('action', 'password_gen')),
        ('t_imgconv', '🖼️', ('action', 'image_convert')),
        ('t_pomodoro', '🍅', ('action', 'pomodoro')),
    ]),
    ('cat_net', '🌐', [
        ('t_dnsboost', '🛰️', ('action', 'dns_boost')),
        ('t_dnsapply', '🧭', ('action', 'dns_apply')),
        ('t_port', '🔌', ('action', 'port_check')),
        ('t_speedtest', '⏰', ('action', 'speed_test')),
        ('t_netstatus', '📶', ('settings', 'ms-settings:network-status')),
        ('t_adapters', '🛜', ('applet', 'ncpa.cpl')),
        ('t_flushdns', '💨', ('action', 'flush_dns')),
        ('t_proxy', '🕵️', ('settings', 'ms-settings:network-proxy')),
        ('t_vpn', '🌍', ('settings', 'ms-settings:network-vpn')),
    ]),
    ('cat_sys', '🏠', [
        ('t_update', '⬇️', ('settings', 'ms-settings:windowsupdate')),
        ('t_security', '🛡️', ('settings', 'windowsdefender:')),
        ('t_restore', '⏪', ('exe', ['rstrui.exe'])),
        ('t_syscheck', '🛟', ('action', 'sys_check')),
        ('t_devmgr', '🪛', ('msc', 'devmgmt.msc')),
        ('t_lock', '🔒', ('action', 'lock_screen')),
        ('t_lightswitch', '🌓', ('action', 'toggle_theme')),
        ('t_classicmenu', 'MOUSE_CARD', ('action', 'classic_context')),
        ('t_sound', '🔊', ('exe', ['mmsys.cpl'])),
        ('t_micpriv', '🎤', ('settings', 'ms-settings:privacy-microphone')),
        ('t_campriv', '📷', ('settings', 'ms-settings:privacy-webcam')),
    ]),
    ('superuser', '👑', [
        ('su_god', '🏰', ('shell', 'shell:::{ED7BA470-8E54-465E-825C-99712043E01C}')),
        ('su_dev', '💻', ('settings', 'ms-settings:developers')),
        ('su_msconfig', 'GEAR_CARD', ('exe', ['msconfig.exe'])),
        ('su_regedit', '📝', ('win', ['regedit.exe'])),
        ('su_gpedit', '📜', ('msc', 'gpedit.msc')),
        ('su_services', '🔔', ('msc', 'services.msc')),
        ('su_envvars', '🧬', ('exe', ['rundll32.exe', 'sysdm.cpl,EditEnvironmentVariables'])),
        ('su_startup', '🌄', ('shell', 'shell:startup')),
        ('su_sys32',    '📂', ('shell', r'%WINDIR%\System32')),
    ]),
]

# Some tools are hidden where they cannot work:
#  - classic context-menu: pointless on Windows 10 (menu already classic), and
#    inoperative in MSIX (HKCU writes are virtualized into a private hive
#    Explorer never reads; the Store denied unvirtualizedResources — 10.6.3).
#  - dark/light theme toggle: same MSIX virtualization problem (the theme
#    keys would change only inside our container).
try:
    _hidden = set()
    if sys.getwindowsversion().build < 22000:
        _hidden.add('t_classicmenu')
    if _is_msix():
        _hidden.update(('t_classicmenu', 't_lightswitch', 't_dnsapply',
                        't_syscheck'))
    try:
        if psutil.sensors_battery() is None:
            _hidden.add('t_batthealth')     # desktops: nothing to report on
    except Exception:
        _hidden.add('t_batthealth')
    if _hidden:
        TOOLS_CATALOG = [
            (cat, icon, [t for t in tools if t[0] not in _hidden])
            for cat, icon, tools in TOOLS_CATALOG]
except Exception as _swallowed:
    _note('<module>', _swallowed)

# ── DNS Boost: benchmark popular resolvers, IPv4 + IPv6 (v2.8) ──────────
# Measurement sends real DNS queries over UDP/53 and times the reply,
# like DNS Benchmark. Applying a resolver is a separate, confirmed step:
# an elevated PowerShell (UAC) sets it on the active adapters, with a
# one-click revert to automatic. Blocked in the MSIX sandbox, where the
# Apply buttons are hidden and the catalog entry is removed.
import struct as _struct

DNS_PROVIDERS = [
    ('Cloudflare',         ['1.1.1.1', '1.0.0.1'],
                           ['2606:4700:4700::1111', '2606:4700:4700::1001']),
    ('Google',             ['8.8.8.8', '8.8.4.4'],
                           ['2001:4860:4860::8888', '2001:4860:4860::8844']),
    ('Quad9',              ['9.9.9.9', '149.112.112.112'],
                           ['2620:fe::fe', '2620:fe::9']),
    ('OpenDNS',            ['208.67.222.222', '208.67.220.220'],
                           ['2620:119:35::35', '2620:119:53::53']),
    ('AdGuard',            ['94.140.14.14', '94.140.15.15'],
                           ['2a10:50c0::ad1:ff', '2a10:50c0::ad2:ff']),
    ('Cloudflare Malware', ['1.1.1.2', '1.0.0.2'],
                           ['2606:4700:4700::1112', '2606:4700:4700::1002']),
    ('Quad9 Unsecured',    ['9.9.9.10', '149.112.112.10'],
                           ['2620:fe::10', '2620:fe::fe:10']),
    ('DNS.SB',             ['185.222.222.222', '45.11.45.11'],
                           ['2a09::', '2a11::']),
    ('Mullvad',            ['194.242.2.2', '194.242.2.3'],
                           ['2a07:e340::2', '2a07:e340::3']),
    ('ControlD',           ['76.76.2.0', '76.76.10.0'],
                           ['2606:1a40::', '2606:1a40:1::']),
    ('CleanBrowsing',      ['185.228.168.9', '185.228.169.9'],
                           ['2a0d:2a00:1::2', '2a0d:2a00:2::2']),
    ('Yandex',             ['77.88.8.8', '77.88.8.1'],
                           ['2a02:6b8::feed:0ff', '2a02:6b8:0:1::feed:0ff']),
    ('Verisign',           ['64.6.64.6', '64.6.65.6'],
                           ['2620:74:1b::1:1', '2620:74:1c::2:2']),
    ('Comodo Secure',      ['8.26.56.26', '8.20.247.20'], ['']),
    ('Level3',             ['4.2.2.1', '4.2.2.2'], ['']),
]

def _dns_query_packet(hostname, qtype=1):
    """Build a minimal DNS query packet. Returns (transaction_id, bytes)."""
    tid = secrets.randbits(16)
    header = _struct.pack('>HHHHHH', tid, 0x0100, 1, 0, 0, 0)  # RD set
    q = b''.join(bytes([len(p)]) + p.encode('ascii')
                 for p in hostname.split('.')) + b'\x00'
    q += _struct.pack('>HH', qtype, 1)   # QTYPE, QCLASS=IN
    return tid, header + q

def dns_latency(server, is_ipv6=False, qtype=1, timeout=1.0,
                host='www.microsoft.com'):
    """One DNS query latency in ms, or None on timeout/error."""
    tid, pkt = _dns_query_packet(host, qtype)
    fam = socket.AF_INET6 if is_ipv6 else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        t0 = time.perf_counter()
        s.sendto(pkt, (server, 53))
        data, addr = s.recvfrom(512)
        dt = (time.perf_counter() - t0) * 1000.0
        if not addr or addr[0] != server:
            return None   # answer came from someone else — ignore it
        if len(data) >= 2 and _struct.unpack('>H', data[:2])[0] == tid:
            return dt
        return None
    except Exception as _swallowed:
        _note('dns_latency', _swallowed)
        return None
    finally:
        try: s.close()
        except Exception as _swallowed: _note('dns_latency', _swallowed)

def benchmark_dns(server, is_ipv6=False, rounds=4):
    """Median latency (ms) over a few queries; None if every query failed."""
    vals = []
    for _ in range(rounds):
        ms = dns_latency(server, is_ipv6)
        if ms is not None:
            vals.append(ms)
    if not vals:
        return None
    vals.sort()
    return vals[len(vals) // 2]

def _ipv6_available():
    """True if the machine can reach any well-known IPv6 resolver. Probes a few
    so a single down/slow resolver doesn't hide IPv6 entirely."""
    if not socket.has_ipv6:
        return False
    for ip in ('2606:4700:4700::1111', '2001:4860:4860::8888',
               '2620:fe::fe', '2a10:50c0::ad1:ff'):
        if dns_latency(ip, is_ipv6=True, timeout=1.5) is not None:
            return True
    return False

def get_current_dns():
    """The IPv4 DNS server(s) the machine is currently using, so the user can
    compare their latency against the public resolvers. Best-effort."""
    try:
        cmd = [_powershell_exe(), '-NoProfile', '-NonInteractive', '-Command',
               '(Get-DnsClientServerAddress -AddressFamily IPv4).ServerAddresses']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6,
                           startupinfo=_silent_startupinfo())
        out = []
        for line in (r.stdout or '').splitlines():
            a = line.strip()
            if (a and a not in out and not a.startswith('127.')
                    and not a.startswith('169.254.') and ':' not in a):
                out.append(a)
        return out
    except Exception as _swallowed:
        _note('get_current_dns', _swallowed)
        return []


# ── New tools backend: port checker, DNS apply, SHA-256, QR, password ──
_PROTECTED_PIDS = {0, 4}
_PROTECTED_NAMES = {'system', 'registry', 'smss.exe', 'csrss.exe',
                    'wininit.exe', 'winlogon.exe', 'services.exe',
                    'lsass.exe', 'svchost.exe', 'dwm.exe', 'fontdrvhost.exe'}

def scan_port(port):
    """Who is using `port`? [{pid, name, exe, proto, addr, status}].
    Best-effort: other users' processes may hide their name without admin."""
    out, seen = [], set()
    try:
        conns = psutil.net_connections(kind='inet')
    except Exception as _swallowed:
        _note('scan_port', _swallowed)
        return out
    for c in conns:
        try:
            if not c.laddr or c.laddr.port != port:
                continue
            proto = 'TCP' if c.type == socket.SOCK_STREAM else 'UDP'
            key = (c.pid, proto, c.laddr.ip)
            if key in seen:
                continue
            seen.add(key)
            name, exe = '', ''
            if c.pid:
                try:
                    pr = psutil.Process(c.pid)
                    name = pr.name() or ''
                    try:
                        exe = pr.exe() or ''
                    except Exception:
                        exe = ''
                except Exception:
                    name = ''
            out.append({'pid': c.pid or 0, 'name': name or '?', 'exe': exe,
                        'proto': proto, 'addr': c.laddr.ip,
                        'status': c.status or ''})
        except Exception as _swallowed:
            _note('scan_port', _swallowed)
    out.sort(key=lambda r: (r['proto'] != 'TCP', r['pid']))
    return out

def port_protected(pid, name):
    return (pid in _PROTECTED_PIDS or pid == os.getpid()
            or (name or '').lower() in _PROTECTED_NAMES)

def kill_pid(pid):
    """Terminate, then kill after a grace period. True if it is gone."""
    try:
        pr = psutil.Process(pid)
        pr.terminate()
        try:
            pr.wait(timeout=3)
        except psutil.TimeoutExpired:
            pr.kill()
            pr.wait(timeout=3)
        return True
    except psutil.NoSuchProcess:
        return True
    except Exception as _swallowed:
        _note('kill_pid', _swallowed)
        return False

def _dns_apply_elevated(servers):
    """Set (servers=[v4, v6]) or reset (servers=None) DNS on the adapters
    that carry a default gateway, via one elevated PowerShell (UAC prompt).
    Only fixed resolver IPs from DNS_PROVIDERS ever reach this — never user
    input — and they are re-validated here before touching the command."""
    if servers is not None:
        import ipaddress
        for ip in servers:
            ipaddress.ip_address(ip)   # raises on anything that is not an IP
    idx = ('(Get-NetIPConfiguration | Where-Object {$_.IPv4DefaultGateway} '
           '| Select-Object -ExpandProperty InterfaceIndex)')
    if servers:
        inner = (f"Set-DnsClientServerAddress -InterfaceIndex {idx} "
                 f"-ServerAddresses ('{servers[0]}','{servers[1]}')")
    else:
        inner = f"Set-DnsClientServerAddress -InterfaceIndex {idx} -ResetServerAddresses"
    # outer (unelevated) PowerShell launches the inner one with -Verb RunAs
    # and reports its exit code; declining UAC throws -> non-zero.
    outer = ("try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru "
             "-WindowStyle Hidden -ArgumentList '-NoProfile','-NonInteractive',"
             f"'-Command','{inner}'; exit $p.ExitCode }} catch {{ exit 1 }}")
    try:
        r = subprocess.run(
            [_sys32(r'WindowsPowerShell\v1.0\powershell.exe'),
             '-NoProfile', '-NonInteractive', '-Command', outer],
            capture_output=True, text=True, timeout=120,
            startupinfo=_silent_startupinfo())
        return r.returncode == 0
    except Exception as _swallowed:
        _note('_dns_apply_elevated', _swallowed)
        return False

def file_sha256(path, progress=None):
    """SHA-256 hex digest, read in chunks; progress(done, total) optional."""
    import hashlib
    h = hashlib.sha256()
    total = os.path.getsize(path)
    done = 0
    with open(path, 'rb') as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return h.hexdigest()

def make_password(length=16, symbols=True):
    import secrets as _secrets
    import string as _string
    pools = [_string.ascii_uppercase, _string.ascii_lowercase, _string.digits]
    if symbols:
        pools.append('!@#$%&*?')
    # one of each class first, then fill — shuffled with a CSPRNG
    chars = [_secrets.choice(p) for p in pools]
    alphabet = ''.join(pools)
    chars += [_secrets.choice(alphabet) for _ in range(max(0, length - len(chars)))]
    _secrets.SystemRandom().shuffle(chars)
    return ''.join(chars[:length])

def qr_image(text, scale=12, border=4):
    """QR code as a PIL Image (segno, pure Python). None on failure."""
    try:
        import segno
        from PIL import Image
        qr = segno.make(text, error='m')
        matrix = [list(row) for row in qr.matrix]
        n = len(matrix)
        size = (n + border * 2) * scale
        img = Image.new('RGB', (size, size), 'white')
        px = img.load()
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    for dy in range(scale):
                        for dx in range(scale):
                            px[(x + border) * scale + dx,
                               (y + border) * scale + dy] = (17, 17, 17)
        return img
    except Exception as _swallowed:
        _note('qr_image', _swallowed)
        return None

def copy_image_to_clipboard(img):
    """Put a PIL Image on the Windows clipboard as CF_DIB. True on success."""
    try:
        import io
        buf = io.BytesIO()
        img.convert('RGB').save(buf, 'BMP')
        dib = buf.getvalue()[14:]          # strip BMP file header -> DIB
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            GMEM_MOVEABLE = 0x0002
            hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib))
            if not hmem:
                return False
            ptr = kernel32.GlobalLock(hmem)
            ctypes.memmove(ptr, dib, len(dib))
            kernel32.GlobalUnlock(hmem)
            CF_DIB = 8
            return bool(user32.SetClipboardData(CF_DIB, hmem))
        finally:
            user32.CloseClipboard()
    except Exception as _swallowed:
        _note('copy_image_to_clipboard', _swallowed)
        return False

def convert_images(paths, fmt, max_width, quality, progress=None):
    """Batch-convert images to fmt ('WEBP'|'JPEG'|'PNG'), shrinking wider
    ones to max_width (never enlarging). Results land in a 'converted'
    folder next to each original; originals are never overwritten and an
    existing output name gets a -1/-2 suffix instead of being replaced.
    EXIF orientation is applied; alpha is flattened onto white for JPEG.
    A file that fails is skipped, the batch continues.
    Returns {'done','failed','before','after'} (bytes for the sizes)."""
    from PIL import Image, ImageOps
    # Explicit decompression-bomb guard for user-picked files: refuse to
    # decode images above 100 MP instead of relying on Pillow's default.
    Image.MAX_IMAGE_PIXELS = 100_000_000
    ext = {'WEBP': '.webp', 'JPEG': '.jpg', 'PNG': '.png'}[fmt]
    out = {'done': 0, 'failed': 0, 'before': 0, 'after': 0}
    for i, path in enumerate(paths):
        if progress:
            progress(i, len(paths))
        try:
            out['before'] += os.path.getsize(path)
            with Image.open(path) as im:
                im.seek(0)                      # animated: first frame
                im = ImageOps.exif_transpose(im)
                if max_width and im.width > max_width:
                    h = max(1, round(im.height * max_width / im.width))
                    im = im.resize((max_width, h), Image.LANCZOS)
                if fmt == 'JPEG':
                    if im.mode in ('RGBA', 'LA', 'P'):
                        im = im.convert('RGBA')
                        bg = Image.new('RGB', im.size, 'white')
                        bg.paste(im, mask=im.split()[-1])
                        im = bg
                    elif im.mode != 'RGB':
                        im = im.convert('RGB')
                elif fmt == 'WEBP' and im.mode not in ('RGB', 'RGBA'):
                    im = im.convert('RGBA' if 'A' in im.getbands() else 'RGB')
                folder = os.path.join(os.path.dirname(os.path.abspath(path)),
                                      'converted')
                os.makedirs(folder, exist_ok=True)
                stem = os.path.splitext(os.path.basename(path))[0]
                dest = os.path.join(folder, stem + ext)
                n = 1
                while os.path.exists(dest):
                    dest = os.path.join(folder, f'{stem}-{n}{ext}')
                    n += 1
                if fmt == 'PNG':
                    im.save(dest, 'PNG', optimize=True)
                else:
                    im.save(dest, fmt, quality=int(quality), optimize=True)
            out['after'] += os.path.getsize(dest)
            out['done'] += 1
        except Exception as _swallowed:
            _note('convert_images', _swallowed)
            out['failed'] += 1
    if progress:
        progress(len(paths), len(paths))
    return out

def _elevated_ps_proc(inner):
    """Start a fixed PowerShell script elevated (one UAC prompt) and return
    the unelevated launcher process, whose exit code is the elevated
    script's. The script travels as -EncodedCommand (base64), so quoting
    can never break it; only fixed strings built here ever reach it."""
    import base64
    enc = base64.b64encode(inner.encode('utf-16-le')).decode('ascii')
    outer = ("try { $p = Start-Process powershell -Verb RunAs -Wait -PassThru "
             "-WindowStyle Hidden -ArgumentList '-NoProfile','-NonInteractive',"
             f"'-EncodedCommand','{enc}'; exit $p.ExitCode }} catch {{ exit 1 }}")
    return subprocess.Popen(
        [_sys32(r'WindowsPowerShell\v1.0\powershell.exe'),
         '-NoProfile', '-NonInteractive', '-Command', outer],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        startupinfo=_silent_startupinfo())

def create_restore_point():
    """Create a System Restore point via one elevated PowerShell.
    True on success; declining UAC, System Protection being off, or the
    one-restore-point-per-day limit all come back False."""
    inner = ("try { Checkpoint-Computer -Description 'PulseDeck' "
             "-RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop; "
             "exit 0 } catch { exit 1 }")
    try:
        return _elevated_ps_proc(inner).wait(timeout=300) == 0
    except Exception as _swallowed:
        _note('create_restore_point', _swallowed)
        return False

def run_syscheck(stage_cb=None):
    """SFC /scannow then DISM /RestoreHealth in one elevated PowerShell.
    The elevated script reports its stage ('sfc'/'dism'/'done <sfc> <dism>')
    through a small file in %TEMP% — an elevated hidden process has no
    usable stdout — which this polls while waiting, calling stage_cb.
    Returns (sfc_exit, dism_exit), or None if UAC was declined / it failed
    to run at all. The stage file is removed afterwards."""
    import tempfile
    stage_path = os.path.join(
        tempfile.gettempdir(),
        f'pulsedeck_syscheck_{os.getpid()}_{random.randrange(10**6)}.txt')
    if not re.fullmatch(r'[A-Za-z0-9_:\\.\- ]+', stage_path):
        return None                     # never quote anything odd into PS
    inner = (
        "try { "
        f"'sfc' | Out-File -Encoding ascii -FilePath '{stage_path}'; "
        "& \"$env:SystemRoot\\System32\\sfc.exe\" /scannow | Out-Null; "
        "$s = $LASTEXITCODE; "
        f"'dism' | Out-File -Encoding ascii -FilePath '{stage_path}'; "
        "& \"$env:SystemRoot\\System32\\Dism.exe\" /Online "
        "/Cleanup-Image /RestoreHealth | Out-Null; "
        "$d = $LASTEXITCODE; "
        f"\"done $s $d\" | Out-File -Encoding ascii -FilePath '{stage_path}'; "
        "exit 0 } catch { exit 1 }")
    try:
        proc = _elevated_ps_proc(inner)
        deadline = time.time() + 2 * 3600
        seen = ''
        while proc.poll() is None:
            if time.time() > deadline:
                proc.kill()
                return None
            try:
                with open(stage_path, 'r', encoding='ascii',
                          errors='ignore') as fh:
                    stage = fh.read().strip()
            except OSError:
                stage = ''
            if stage and stage != seen:
                seen = stage
                if stage_cb:
                    stage_cb(stage)
            time.sleep(1.0)
        if proc.returncode != 0:
            return None                 # UAC declined or script failed
        with open(stage_path, 'r', encoding='ascii', errors='ignore') as fh:
            parts = fh.read().strip().split()
        if len(parts) == 3 and parts[0] == 'done':
            return int(parts[1]), int(parts[2])
        return None
    except Exception as _swallowed:
        _note('run_syscheck', _swallowed)
        return None
    finally:
        try:
            os.remove(stage_path)
        except OSError:
            pass

def _active_net_kind():
    """'wifi' | 'eth' | None — what carries the default route right now.

    GetBestInterface answers "which interface would route to 8.8.8.8" (pure
    routing-table lookup, no traffic is sent), then GetIfEntry's dwType says
    what that interface physically is (IEEE 802.11 vs Ethernet). Both are
    micro-second Win32 calls, safe to poll."""
    try:
        iphlp = ctypes.windll.iphlpapi
        idx = ctypes.c_ulong()
        dest = ctypes.c_ulong(int.from_bytes(socket.inet_aton('8.8.8.8'), 'little'))
        if iphlp.GetBestInterface(dest, ctypes.byref(idx)) != 0:
            return None

        class _MIB_IFROW(ctypes.Structure):
            _fields_ = [('wszName', ctypes.c_wchar * 256),
                        ('dwIndex', ctypes.c_ulong), ('dwType', ctypes.c_ulong),
                        ('dwMtu', ctypes.c_ulong), ('dwSpeed', ctypes.c_ulong),
                        ('dwPhysAddrLen', ctypes.c_ulong),
                        ('bPhysAddr', ctypes.c_ubyte * 8),
                        ('dwAdminStatus', ctypes.c_ulong),
                        ('dwOperStatus', ctypes.c_ulong),
                        ('dwLastChange', ctypes.c_ulong),
                        ('dwInOctets', ctypes.c_ulong), ('dwInUcastPkts', ctypes.c_ulong),
                        ('dwInNUcastPkts', ctypes.c_ulong), ('dwInDiscards', ctypes.c_ulong),
                        ('dwInErrors', ctypes.c_ulong), ('dwInUnknownProtos', ctypes.c_ulong),
                        ('dwOutOctets', ctypes.c_ulong), ('dwOutUcastPkts', ctypes.c_ulong),
                        ('dwOutNUcastPkts', ctypes.c_ulong), ('dwOutDiscards', ctypes.c_ulong),
                        ('dwOutErrors', ctypes.c_ulong), ('dwOutQLen', ctypes.c_ulong),
                        ('dwDescrLen', ctypes.c_ulong),
                        ('bDescr', ctypes.c_ubyte * 256)]

        row = _MIB_IFROW()
        row.dwIndex = idx.value
        if iphlp.GetIfEntry(ctypes.byref(row)) != 0:
            return None
        IF_TYPE_ETHERNET, IF_TYPE_IEEE80211 = 6, 71
        if row.dwType == IF_TYPE_IEEE80211:
            return 'wifi'
        if row.dwType == IF_TYPE_ETHERNET:
            return 'eth'
        return None
    except Exception as _swallowed:
        _note('_active_net_kind', _swallowed)
        return None

def _wifi_signal_percent():
    """Current Wi-Fi signal strength 0-100, or None (not on Wi-Fi / unavailable).
    'Signal' is the only field netsh prints as a bare 'NN%' value, so matching
    on that shape (rather than the field's label, which netsh localizes to the
    Windows display language) works regardless of language."""
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        r = subprocess.run([_sys32('netsh.exe'), 'wlan', 'show', 'interfaces'],
                            capture_output=True, text=True, timeout=2, startupinfo=si)
        for line in (r.stdout or '').splitlines():
            line = line.strip()
            if ':' not in line:
                continue
            val = line.split(':', 1)[1].strip()
            if val.endswith('%'):
                num = val[:-1].strip()
                if num.isdigit():
                    v = int(num)
                    if 0 <= v <= 100:
                        return v
    except Exception as _swallowed:
        _note('_wifi_signal_percent', _swallowed)
    return None

def _ping_latency_ms(target='1.1.1.1'):
    """Round-trip latency to `target` in ms, or None - one ICMP echo through
    _Pinger (no ping.exe to launch, no localized output to parse)."""
    try:
        p = _Pinger()
        try:
            rtt = p.ping(target, timeout_ms=800)
        finally:
            p.close()
        return int(rtt) if rtt is not None else None
    except Exception as _swallowed:
        _note('_ping_latency_ms', _swallowed)
        return None

_PUBIP_CACHE = ('', 0.0)   # (ip, fetched-at) — see _net_extra

def _net_extra():
    """Active connection's default gateway, DNS servers and public IP.
    Best-effort — each part is independent and degrades to blank."""
    out = {'gateway': '', 'dns': [], 'public_ip': ''}
    try:
        cmd = [_powershell_exe(), '-NoProfile', '-NonInteractive', '-Command',
               "(Get-CimInstance Win32_NetworkAdapterConfiguration -Filter "
               "'IPEnabled=True' | Where-Object {$_.DefaultIPGateway} | "
               "Select-Object -First 1).DefaultIPGateway"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8,
                           startupinfo=_silent_startupinfo())
        for line in (r.stdout or '').splitlines():
            a = line.strip()
            if a and ':' not in a:      # first IPv4 gateway
                out['gateway'] = a; break
    except Exception as _swallowed: _note('_net_extra', _swallowed)
    try:
        out['dns'] = get_current_dns()
    except Exception as _swallowed: _note('_net_extra', _swallowed)
    try:
        # cache for 30 min so reopening the System tab doesn't re-hit the API
        global _PUBIP_CACHE
        ip, ts = _PUBIP_CACHE
        if ip and time.time() - ts < 1800:
            out['public_ip'] = ip
        else:
            import urllib.request
            req = urllib.request.Request('https://api.ipify.org',
                                         headers={'User-Agent': 'PulseDeck'})
            # Same 1 MB response cap as _http_json: an IP string is a few
            # dozen bytes, so anything bigger is broken or hostile.
            raw = urllib.request.urlopen(req, timeout=4).read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError('ipify response too large')
            ip = raw.decode().strip()
            out['public_ip'] = ip
            _PUBIP_CACHE = (ip, time.time())
    except Exception as _swallowed: _note('_net_extra', _swallowed)
    return out

def _battery_health():
    """Battery design vs full-charge capacity (→ wear %) and cycle count, from
    the root/wmi battery classes. No admin. Any field may be missing per laptop."""
    out = {}
    try:
        cmd = [_powershell_exe(), '-NoProfile', '-NonInteractive', '-Command',
               "$d=(Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -EA 0).DesignedCapacity;"
               "$f=(Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -EA 0).FullChargedCapacity;"
               "$c=(Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount -EA 0).CycleCount;"
               "[pscustomobject]@{design=$d;full=$f;cycles=$c}|ConvertTo-Json -Compress"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8,
                           startupinfo=_silent_startupinfo())
        if r.stdout:
            d = json.loads(r.stdout)
            def _num(v):
                if isinstance(v, list): v = v[0] if v else None
                try: return int(v)
                except (TypeError, ValueError): return None
            out['design_mwh'] = _num(d.get('design'))
            out['full_mwh'] = _num(d.get('full'))
            out['cycles'] = _num(d.get('cycles'))
    except Exception as _swallowed: _note('_battery_health', _swallowed)
    return out

# ── Diagnostics: hardware self-test (v2.8.2) ───────────────────────────
# Runs every read-only hardware probe and collects what worked / what failed.
# Users hit "Copy" and paste the report into a bug ticket so we can fix things
# on hardware we don't own (e.g. the AMD VRAM bug was a single missing data
# point that this report would have caught at first launch).
def run_diagnostics():
    out = []
    def probe(label, fn):
        try:
            v = fn()
            ok = v not in (None, '', [], 0) and not isinstance(v, bool) or v is True
            out.append((label, 'OK' if ok else 'EMPTY', repr(v)[:120]))
        except Exception as e:
            out.append((label, 'FAIL', f'{type(e).__name__}: {e}'[:120]))
    # CPU / RAM / battery via psutil
    probe('psutil cpu_percent',        lambda: psutil.cpu_percent(0.05))
    probe('psutil cpu_count',          lambda: psutil.cpu_count())
    probe('psutil cpu_freq',           lambda: getattr(psutil.cpu_freq(), 'current', None))
    probe('psutil virtual_memory',     lambda: psutil.virtual_memory().percent)
    probe('psutil sensors_battery',    lambda: getattr(psutil.sensors_battery(), 'percent', None))
    probe('psutil net_io_counters',    lambda: psutil.net_io_counters().bytes_sent)
    probe('psutil disk_io_counters',   lambda: psutil.disk_io_counters().read_bytes)
    probe('psutil disk_partitions',    lambda: len(psutil.disk_partitions(all=False)))
    # Registry / Win32 hardware identity
    probe('CPU name (registry)',       lambda: get_cpu_name())
    probe('GPU name (registry)',       lambda: get_gpu_name())
    probe('VRAM total (registry GB)',  lambda: get_total_vram_gb())
    probe('Taskbar info',              lambda: get_taskbar_info())
    # PDH counters
    probe('CpuFreq PDH',               lambda: CpuFreq().read_ghz())
    def _gpu_probe():
        g = GpuCounter()
        return g.read() if g.ok else None
    probe('GpuCounter PDH',            _gpu_probe)
    # Optional/external
    probe('nvidia-smi power',          _nvidia_smi_power)
    probe('Battery discharge W',       _battery_discharge_w)
    probe('WMI Win32_Processor',       lambda: _wmi_query('Win32_Processor', 'Name')[:1])
    probe('Current DNS',               get_current_dns)
    return out

def format_diagnostics(rows):
    head = (f'PulseDeck {VERSION} — diagnostics\n'
            f'OS: {sys.platform}  ·  Python: {sys.version.split()[0]}\n'
            f'{"-"*68}\n')
    lines = [f'{lbl:30}  {status:5}  {detail}' for lbl, status, detail in rows]
    fails = sum(1 for _, s, _ in rows if s != 'OK')
    summary = f'\n{"-"*68}\n{len(rows) - fails}/{len(rows)} probes OK  ·  {fails} failing'
    return head + '\n'.join(lines) + summary

# ── Weather (Open-Meteo, free, no API key) ─────────────────────────────
def _http_json(url, timeout=6):
    req = urllib.request.Request(url, headers={'User-Agent': 'PulseDeck'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        # Cap the response at 1 MB: every endpoint we call returns a few
        # KB of JSON, so anything bigger is broken or hostile. Callers
        # already treat a failed lookup as "no data" (None / exception).
        raw = r.read(1_000_001)
        if len(raw) > 1_000_000:
            return None
        return json.loads(raw.decode('utf-8', 'ignore'))

_SYSLOC_CACHE = (None, 0.0)   # ((lat, lon) | None, checked-at) — see _system_location

def _system_location(timeout=10):
    """(lat, lon) from the Windows Location Service, or None.

    More accurate AND more private than the IP lookup (nothing leaves the
    machine to get a fix), but only works when the user has Location enabled —
    callers fall back to IP geolocation when this returns None. A registry
    pre-check skips the whole attempt instantly when the system-wide Location
    switch is off, so the common disabled case costs nothing. Results (either
    way) are cached: a fix for 1 h, a failure for 10 min so flipping Location
    on in Settings is picked up within minutes."""
    global _SYSLOC_CACHE
    loc, ts = _SYSLOC_CACHE
    age = time.time() - ts
    if ts and (age < 3600 if loc else age < 600):
        return loc
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                           r'SOFTWARE\Microsoft\Windows\CurrentVersion'
                           r'\CapabilityAccessManager\ConsentStore\location')
        val, _ = winreg.QueryValueEx(k, 'Value')
        winreg.CloseKey(k)
        if str(val).lower() != 'allow':
            _SYSLOC_CACHE = (None, time.time())
            return None
    except OSError:
        pass   # can't tell — let the watcher try
    try:
        ps = (
            "Add-Type -AssemblyName System.Device;"
            "$w=New-Object System.Device.Location.GeoCoordinateWatcher;"
            "$w.Start();$d=(Get-Date).AddSeconds(%d);"
            "while((Get-Date) -lt $d -and ($w.Status -ne 'Ready' -or "
            "$w.Position.Location.IsUnknown)){Start-Sleep -Milliseconds 250};"
            "if(-not $w.Position.Location.IsUnknown){"
            "'{0} {1}' -f $w.Position.Location.Latitude,$w.Position.Location.Longitude};"
            "$w.Stop()" % max(3, timeout - 2))
        r = subprocess.run([_powershell_exe(), '-NoProfile', '-NonInteractive',
                            '-Command', ps],
                           capture_output=True, text=True, timeout=timeout + 4,
                           startupinfo=_silent_startupinfo())
        out = (r.stdout or '').strip().split()
        if len(out) == 2:
            loc = (float(out[0].replace(',', '.')), float(out[1].replace(',', '.')))
            _SYSLOC_CACHE = (loc, time.time())
            return loc
    except Exception as _swallowed:
        _note('_system_location', _swallowed)
    _SYSLOC_CACHE = (None, time.time())
    return None

def weather_icon_name(code):
    if code == 0: return 'wx_clear'
    if code in (1, 2): return 'wx_partly'
    if code == 3: return 'wx_cloudy'
    if code in (45, 48): return 'wx_fog'
    if 51 <= code <= 67: return 'wx_rain'
    if 71 <= code <= 77: return 'wx_snow'
    if 80 <= code <= 82: return 'wx_rain'
    if 85 <= code <= 86: return 'wx_snow'
    if code >= 95: return 'wx_storm'
    return 'wx_cloudy'

def fetch_weather(unit='C', city='', lang='en'):
    """Return a rich weather dict or None. Best-effort.
    Keys: temp, code, city, feels, humidity, wind, wind_unit,
          daily=[{code,tmax,tmin,wd}] (next 3 days).

    lang: the app's current UI language (e.g. 'el'). The geocoder's
    `language` param must match the SCRIPT the city name is typed in — a
    Greek city typed in Greek ('Θεσσαλονίκη') returns zero results unless
    language=el is passed; Latin-script names work fine either way (and
    come back localized as a bonus, e.g. 'London' -> 'Λονδίνο'). If the
    user's app language doesn't match what they typed, retry once with the
    generic 'en' matcher rather than failing outright."""
    try:
        if city:
            # The geocoder only matches non-Latin input when `language` matches
            # the SCRIPT the name is typed in — so besides the app language,
            # also try the language guessed from the text itself (fixes e.g.
            # 'Αθήνα' typed while the app UI is English), then plain 'en'.
            def _script_lang(s):
                for ch in s:
                    o = ord(ch)
                    if 0x0370 <= o <= 0x03FF or 0x1F00 <= o <= 0x1FFF: return 'el'
                    if 0x0400 <= o <= 0x04FF: return 'ru'
                return None
            tries = [lang]
            for cand in (_script_lang(city), 'en'):
                if cand and cand not in tries:
                    tries.append(cand)
            q = urllib.parse.quote(city)
            res = None
            for lng in tries:
                g = _http_json(
                    f'https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language={lng}')
                res = (g or {}).get('results')
                if res:
                    break
            if not res:
                return None
            lat, lon, name = res[0]['latitude'], res[0]['longitude'], res[0].get('name', city)
        else:
            # Prefer the Windows Location Service (exact, nothing sent to a
            # third party for the fix); fall back to IP geolocation when
            # Location is off or no fix arrives.
            loc = _system_location()
            if loc:
                lat, lon = loc
                name = ''
                try:
                    rg = _http_json(
                        'https://api.bigdatacloud.net/data/reverse-geocode-client'
                        f'?latitude={lat}&longitude={lon}&localityLanguage={lang}')
                    name = (rg or {}).get('city') or (rg or {}).get('locality') or ''
                except Exception as _swallowed:
                    _note('fetch_weather', _swallowed)
            else:
                g = _http_json('https://ipapi.co/json/')
                lat, lon = g['latitude'], g['longitude']
                name = g.get('city', '')
        # Open-Meteo only serves celsius/fahrenheit — for Kelvin fetch °C and
        # shift by +273.15 locally (temp, feels, and the daily min/max alike).
        tu = 'fahrenheit' if unit == 'F' else 'celsius'
        wu = 'mph' if unit == 'F' else 'kmh'
        _cv = (lambda v: v + 273.15) if unit == 'K' else (lambda v: v)
        w = _http_json(
            f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}'
            f'&current=temperature_2m,apparent_temperature,relative_humidity_2m,'
            f'wind_speed_10m,weather_code'
            f'&daily=weather_code,temperature_2m_max,temperature_2m_min'
            f'&forecast_days=4&timezone=auto&temperature_unit={tu}&wind_speed_unit={wu}')
        cur = w['current']
        out = {'temp': round(_cv(cur['temperature_2m'])), 'code': int(cur['weather_code']),
               'city': name,
               'feels': round(_cv(cur.get('apparent_temperature', cur['temperature_2m']))),
               'humidity': int(cur.get('relative_humidity_2m', 0)),
               'wind': round(cur.get('wind_speed_10m', 0)),
               'wind_unit': ('mph' if unit == 'F' else 'km/h')}
        import datetime
        d = w.get('daily') or {}
        codes = d.get('weather_code') or []
        tmax = d.get('temperature_2m_max') or []
        tmin = d.get('temperature_2m_min') or []
        times = d.get('time') or []
        daily = []
        for i in range(1, min(4, len(codes))):
            try: wd = datetime.date.fromisoformat(times[i]).weekday()
            except Exception: wd = 0
            daily.append({'code': int(codes[i]), 'tmax': round(_cv(tmax[i])),
                          'tmin': round(_cv(tmin[i])), 'wd': wd})
        out['daily'] = daily
        return out
    except Exception as _swallowed:
        _note('fetch_weather', _swallowed)
        return None


# ── CPU name ───────────────────────────────────────────────────────────
def get_cpu_name():
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                           r'HARDWARE\DESCRIPTION\System\CentralProcessor\0')
        val, _ = winreg.QueryValueEx(k, 'ProcessorNameString')
        winreg.CloseKey(k)
        # tidy: drop "(R)", "(TM)", "CPU", and the trailing "@ x.xGHz"
        name = val.strip()
        for junk in ('(R)', '(TM)', '(r)', '(tm)'):
            name = name.replace(junk, '')
        name = name.split('@')[0].replace('CPU', '').strip()
        return ' '.join(name.split())
    except Exception as _swallowed:
        _note('get_cpu_name', _swallowed)
        return 'CPU'

# ── GPU utilization via PDH (locale-independent, no external tools) ────
import ctypes.wintypes as _wt

class _PDH_FMT_COUNTERVALUE(ctypes.Structure):
    _fields_ = [("CStatus", _wt.DWORD), ("doubleValue", ctypes.c_double)]

class _PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [("szName", _wt.LPWSTR), ("FmtValue", _PDH_FMT_COUNTERVALUE)]

_PDH_FMT_DOUBLE = 0x00000200
_PDH_MORE_DATA  = 0x800007D2

class GpuCounter:
    """Reads GPU 3D-engine utilization % and dedicated VRAM usage via PDH."""
    PATH_UTIL      = r'\GPU Engine(*engtype_3D)\Utilization Percentage'
    PATH_MEM       = r'\GPU Process Memory(*)\Dedicated Usage'
    PATH_MEM_LIMIT = r'\GPU Adapter Memory(*)\Dedicated Limit'

    def __init__(self):
        self.ok = False
        self._cm = None
        try:
            self._pdh = ctypes.windll.pdh
            self._q = _wt.HANDLE()
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) != 0:
                return
            self._c = _wt.HANDLE()
            if self._pdh.PdhAddEnglishCounterW(self._q, self.PATH_UTIL, 0, ctypes.byref(self._c)) != 0:
                return
            cm = _wt.HANDLE()   # VRAM usage counter is optional
            if self._pdh.PdhAddEnglishCounterW(self._q, self.PATH_MEM, 0, ctypes.byref(cm)) == 0:
                self._cm = cm
            cl = _wt.HANDLE()   # VRAM limit counter is optional
            self._cl = None
            if self._pdh.PdhAddEnglishCounterW(self._q, self.PATH_MEM_LIMIT, 0, ctypes.byref(cl)) == 0:
                self._cl = cl
            self._pdh.PdhCollectQueryData(self._q)   # prime
            self.ok = True
        except Exception:
            self.ok = False

    def _read_counter(self, counter, aggregate='sum'):
        if not counter:
            return None
        size = _wt.DWORD(0); count = _wt.DWORD(0)
        st = self._pdh.PdhGetFormattedCounterArrayW(
            counter, _PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), None) & 0xFFFFFFFF
        if st != _PDH_MORE_DATA or size.value == 0:
            return None
        buf = (ctypes.c_byte * size.value)()
        st = self._pdh.PdhGetFormattedCounterArrayW(
            counter, _PDH_FMT_DOUBLE, ctypes.byref(size), ctypes.byref(count), buf) & 0xFFFFFFFF
        if st != 0:
            return None
        items = ctypes.cast(buf, ctypes.POINTER(_PDH_FMT_COUNTERVALUE_ITEM_W))
        result = 0.0
        for i in range(count.value):
            v = max(0.0, items[i].FmtValue.doubleValue)
            if aggregate == 'max':
                result = max(result, v)
            else:
                result += v
        return result

    def _sum(self, counter):
        return self._read_counter(counter, 'sum')

    def read(self):
        """Returns (utilization_percent | None, vram_used_gb | None, vram_total_gb | None)."""
        if not self.ok:
            return (None, None, None)
        try:
            if (self._pdh.PdhCollectQueryData(self._q) & 0xFFFFFFFF) != 0:
                return (None, None, None)
            util = self._sum(self._c)
            mem = self._sum(self._cm)
            limit = self._read_counter(self._cl, 'max')
            upct = int(min(100, round(util))) if util is not None else None
            mgb = (mem / 1073741824) if mem else None
            lgb = (limit / 1073741824) if limit else None
            return (upct, mgb, lgb)
        except Exception as _swallowed:
            _note('GpuCounter.read', _swallowed)
            return (None, None, None)

# ── Live CPU frequency via PDH (psutil reports only the static base clock) ──
class CpuFreq:
    PATH = r'\Processor Information(_Total)\% Processor Performance'

    def __init__(self):
        self.ok = False
        self.base_mhz = self._nominal()
        try:
            self._pdh = ctypes.windll.pdh
            self._q = _wt.HANDLE()
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._q)) != 0:
                return
            self._c = _wt.HANDLE()
            if self._pdh.PdhAddEnglishCounterW(self._q, self.PATH, 0, ctypes.byref(self._c)) != 0:
                return
            self._pdh.PdhCollectQueryData(self._q)   # prime
            self.ok = True
        except Exception:
            self.ok = False

    def _nominal(self):
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r'HARDWARE\DESCRIPTION\System\CentralProcessor\0')
            v, _ = winreg.QueryValueEx(k, '~MHz')
            winreg.CloseKey(k)
            return float(v)
        except Exception as _swallowed:
            _note('CpuFreq._nominal', _swallowed)
            return None

    def read_ghz(self):
        """Live frequency in GHz (base × performance%), or None."""
        if not self.ok or not self.base_mhz:
            return None
        try:
            if (self._pdh.PdhCollectQueryData(self._q) & 0xFFFFFFFF) != 0:
                return None
            val = _PDH_FMT_COUNTERVALUE(); typ = _wt.DWORD(0)
            st = self._pdh.PdhGetFormattedCounterValue(
                self._c, _PDH_FMT_DOUBLE, ctypes.byref(typ), ctypes.byref(val)) & 0xFFFFFFFF
            if st != 0:
                return None
            return (self.base_mhz * val.doubleValue / 100.0) / 1000.0
        except Exception as _swallowed:
            _note('CpuFreq.read_ghz', _swallowed)
            return None

# ── Global hotkeys + PowerToys-style utilities (v2.13) ────────────────
# RegisterHotKey(hWnd=None) posts WM_HOTKEY to the *calling thread's* queue, so
# the hotkeys live on their own thread with a plain GetMessage pump and never
# touch the Tk main loop. Callbacks are marshalled back with root.after().

_u32 = ctypes.WinDLL('user32', use_last_error=True)
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 1, 2, 4, 8, 0x4000
_WM_HOTKEY, _WM_QUIT = 0x0312, 0x0012

# Same chords PowerToys uses, so muscle memory carries over. If PowerToys (or
# anything else) already owns one, RegisterHotKey fails and we simply report
# the hotkey as unavailable — the tool still runs from the Tools tab.
HOTKEYS = {
    'colorpicker': (MOD_WIN | MOD_SHIFT, ord('C'), 'Win+Shift+C'),
    'alwaysontop': (MOD_WIN | MOD_CONTROL, ord('T'), 'Win+Ctrl+T'),
}


class _HotkeyManager(threading.Thread):
    """Owns the global hotkeys on a dedicated message-pump thread."""

    def __init__(self, root):
        super().__init__(daemon=True, name='Hotkeys')
        self.root = root
        self._actions = {}        # id -> callable
        self._names = {}          # name -> id
        self.active = {}          # name -> bool (did registration succeed?)
        self._tid = None
        self._pending = []        # [(name, callback)] queued before the thread ran
        self._stop = False

    def bind(self, name, callback):
        self._pending.append((name, callback))

    def _register_all(self):
        for i, (name, cb) in enumerate(self._pending, start=0xB000):
            spec = HOTKEYS.get(name)
            if not spec:
                continue
            mods, vk, _label = spec
            ok = bool(_u32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk))
            self.active[name] = ok
            if ok:
                self._actions[i] = cb
                self._names[name] = i

    def run(self):
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        try:
            self._register_all()
        except Exception as _swallowed:
            _note('_HotkeyManager.run', _swallowed)
            return
        msg = wintypes.MSG()
        while not self._stop:
            r = _u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r <= 0:
                break
            if msg.message == _WM_HOTKEY:
                cb = self._actions.get(msg.wParam)
                if cb:
                    # hop to the UI thread; Tk is not thread-safe
                    try:
                        self.root.after(0, cb)
                    except Exception as _swallowed:
                        _note('_HotkeyManager.run', _swallowed)
        for i in self._actions:
            try: _u32.UnregisterHotKey(None, i)
            except Exception as _swallowed: _note('_HotkeyManager.run', _swallowed)

    def stop(self):
        self._stop = True
        if self._tid:
            try: _u32.PostThreadMessageW(self._tid, _WM_QUIT, 0, 0)
            except Exception as _swallowed: _note('_HotkeyManager.stop', _swallowed)


# ── Always on top ──────────────────────────────────────────────────────
GWL_EXSTYLE   = -20
WS_EX_TOPMOST = 0x00000008
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
_SWP_KEEP = 0x0001 | 0x0002 | 0x0010          # NOSIZE | NOMOVE | NOACTIVATE


def toggle_always_on_top(skip_hwnds=()):
    """Pin/unpin the foreground window. Returns (title, pinned) or None.

    Windows owned by an elevated process cannot be restyled by a normal-rights
    app, so the call is verified by reading the style back instead of trusting
    the return value.
    """
    try:
        _u32.GetForegroundWindow.restype = wintypes.HWND
        _u32.GetWindowLongW.restype = ctypes.c_long
        hwnd = _u32.GetForegroundWindow()
        if not hwnd or hwnd in skip_hwnds:
            return None
        # never pin the desktop or the shell
        cls = ctypes.create_unicode_buffer(256)
        _u32.GetClassNameW(hwnd, cls, 256)
        if cls.value in ('Progman', 'WorkerW', 'Shell_TrayWnd'):
            return None
        n = _u32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        _u32.GetWindowTextW(hwnd, buf, n + 1)
        was = bool(_u32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
        target = HWND_NOTOPMOST if was else HWND_TOPMOST
        _u32.SetWindowPos(hwnd, wintypes.HWND(target), 0, 0, 0, 0, _SWP_KEEP)
        now = bool(_u32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
        if now == was:
            return (buf.value, None)          # refused (elevated window)
        return (buf.value, now)
    except Exception as _swallowed:
        _note('toggle_always_on_top', _swallowed)
        return None


# ── Colour picker ──────────────────────────────────────────────────────
class ColorPicker:
    """Screen colour picker.

    The screen is captured once on activation and every reading comes from that
    bitmap, so the magnifier shows exact pixels and nothing samples our own
    overlay. A full-screen, almost-invisible window sits on top purely to
    swallow the click — otherwise the click that picks a colour would also land
    on whatever is underneath.
    """
    ZOOM = 11          # magnifier pixels across
    CELL = 13          # screen px per magnified pixel

    def __init__(self, widget):
        self.w = widget
        self.shot = None
        self.scrim = None
        self.panel = None
        self._job = None
        self._hex = '#000000'

    def open(self):
        if self.scrim is not None:
            return
        try:
            from PIL import ImageGrab
            self.vx = _u32.GetSystemMetrics(76); self.vy = _u32.GetSystemMetrics(77)
            self.vw = _u32.GetSystemMetrics(78); self.vh = _u32.GetSystemMetrics(79)
            self.shot = ImageGrab.grab(
                bbox=(self.vx, self.vy, self.vx + self.vw, self.vy + self.vh),
                all_screens=True).convert('RGB')
        except Exception as _swallowed:
            _note('ColorPicker.open', _swallowed)
            return
        root = self.w.root
        # click catcher: invisible, but a real window, so the pick-click is eaten
        self.scrim = tk.Toplevel(root)
        self.scrim.overrideredirect(True)
        self.scrim.geometry(f'{self.vw}x{self.vh}+{self.vx}+{self.vy}')
        self.scrim.configure(bg='black')
        self.scrim.attributes('-alpha', 0.01)
        self.scrim.attributes('-topmost', True)
        self.scrim.config(cursor='crosshair')
        self.scrim.bind('<Button-1>', lambda e: self.take())
        self.scrim.bind('<Button-3>', lambda e: self.close())
        self.scrim.bind('<Escape>',   lambda e: self.close())
        self.scrim.focus_force()

        T = CUST_THEME
        self.panel = tk.Toplevel(root)
        self.panel.overrideredirect(True)
        self.panel.attributes('-topmost', True)
        self.panel.configure(bg=T['line'])
        inner = tk.Frame(self.panel, bg=T['panel']); inner.pack(padx=1, pady=1)
        self.cv = tk.Canvas(inner, width=self.ZOOM * self.CELL, height=self.ZOOM * self.CELL,
                            highlightthickness=0, bd=0, bg=T['panel'])
        self.cv.pack(padx=6, pady=(6, 4))
        row = tk.Frame(inner, bg=T['panel']); row.pack(fill='x', padx=6, pady=(0, 6))
        self.sw = tk.Frame(row, width=22, height=22, bg='#000000',
                           highlightthickness=1, highlightbackground=T['line'])
        self.sw.pack(side='left'); self.sw.pack_propagate(False)
        self.lbl = tk.Label(row, text='#000000', fg=T['text'], bg=T['panel'],
                            font=('Consolas', 11, 'bold'))
        self.lbl.pack(side='left', padx=8)
        self.rgb = tk.Label(inner, text='', fg=T['muted'], bg=T['panel'],
                            font=('Segoe UI', 8))
        self.rgb.pack(padx=6, pady=(0, 6))
        self._tick()

    def _pixel(self, x, y):
        px = min(max(x - self.vx, 0), self.vw - 1)
        py = min(max(y - self.vy, 0), self.vh - 1)
        return self.shot.getpixel((px, py))

    def _tick(self):
        if self.scrim is None:
            return
        try:
            pt = wintypes.POINT(); _u32.GetCursorPos(ctypes.byref(pt))
            r, g, b = self._pixel(pt.x, pt.y)
            self._hex = f'#{r:02X}{g:02X}{b:02X}'
            self.lbl.config(text=self._hex)
            self.sw.config(bg=self._hex)
            self.rgb.config(text=f'RGB {r}, {g}, {b}')
            # magnifier
            self.cv.delete('all')
            half = self.ZOOM // 2
            for iy in range(self.ZOOM):
                for ix in range(self.ZOOM):
                    cr, cg, cb = self._pixel(pt.x + ix - half, pt.y + iy - half)
                    self.cv.create_rectangle(ix * self.CELL, iy * self.CELL,
                                             (ix + 1) * self.CELL, (iy + 1) * self.CELL,
                                             fill=f'#{cr:02X}{cg:02X}{cb:02X}', width=0)
            c = half * self.CELL
            self.cv.create_rectangle(c, c, c + self.CELL, c + self.CELL,
                                     outline='#ffffff', width=2)
            # keep the panel near the cursor but on-screen
            pw, ph = 170, 200
            x = pt.x + 24 if pt.x + 24 + pw < self.vx + self.vw else pt.x - pw - 24
            y = pt.y + 24 if pt.y + 24 + ph < self.vy + self.vh else pt.y - ph - 24
            self.panel.geometry(f'+{x}+{y}')
            self.panel.lift()
            if _u32.GetAsyncKeyState(0x1B) & 0x8000:      # Esc, even without focus
                self.close(); return
        except Exception:
            self.close(); return
        self._job = self.w.root.after(40, self._tick)

    def take(self):
        val = self._hex
        self.close()
        try:
            self.w.root.clipboard_clear()
            self.w.root.clipboard_append(val)
            self.w.root.update()
        except Exception as _swallowed:
            _note('ColorPicker.take', _swallowed)
        try:
            self.w._toast(val + '  ' + _TOOLS_T(self.w.lang, 'cp_copied'))
        except Exception as _swallowed:
            _note('ColorPicker.take', _swallowed)

    def close(self):
        if self._job:
            try: self.w.root.after_cancel(self._job)
            except Exception as _swallowed: _note('ColorPicker.close', _swallowed)
            self._job = None
        for attr in ('panel', 'scrim'):
            win = getattr(self, attr, None)
            if win is not None:
                try: win.destroy()
                except Exception as _swallowed: _note('ColorPicker.close', _swallowed)
                setattr(self, attr, None)
        self.shot = None          # ~19 MB of screenshot — let it go straight away
        try: _trim_working_set()
        except Exception as _swallowed: _note('ColorPicker.close', _swallowed)


def _TOOLS_T(lang, key):
    return CUST_LABELS.get(lang, CUST_LABELS['en']).get(key, key)


# ── Bulk rename ────────────────────────────────────────────────────────
_BAD_NAME_CHARS = set('<>:"/\\|?*')


def plan_rename(names, find, replace, use_regex=False, match_case=False,
                include_ext=False):
    """Work out the new name for each file. Pure function so it is testable.

    Returns [(old, new, problem)] where problem is None, 'invalid', 'duplicate'
    or 'exists'. Nothing is renamed here — the UI previews this first.
    """
    out = []
    if not find:
        return [(n, n, None) for n in names]
    if use_regex:
        try:
            rx = re.compile(find, 0 if match_case else re.IGNORECASE)
        except re.error:
            return [(n, n, 'invalid') for n in names]

    def apply(text):
        if use_regex:
            try:
                return rx.sub(replace, text)
            except re.error:
                return text
        if match_case:
            return text.replace(find, replace)
        # case-insensitive literal replace
        low, needle, res, i = text.lower(), find.lower(), [], 0
        while True:
            j = low.find(needle, i)
            if j < 0:
                res.append(text[i:]); break
            res.append(text[i:j]); res.append(replace); i = j + len(needle)
        return ''.join(res)

    seen = {}
    for name in names:
        stem, ext = (name, '') if include_ext else os.path.splitext(name)
        new = apply(stem) + ext
        problem = None
        # 255 is the per-component limit on NTFS; without this the preview shows
        # a green "will rename" that then fails when it is actually applied
        if (not new or new in ('.', '..') or set(new) & _BAD_NAME_CHARS
                or len(new) > 255):
            problem = 'invalid'
        elif new.lower() in seen and new.lower() != name.lower():
            problem = 'duplicate'
        seen.setdefault(new.lower(), name)
        out.append((name, new, problem))
    return out


def apply_rename(folder, plan):
    """Rename per a plan. Two passes through temporary names so swaps and
    shifted sequences (a->b, b->c) don't collide. Returns (done, errors)."""
    todo = [(o, n) for o, n, p in plan if p is None and n != o]
    if not todo:
        return 0, []
    errors = []
    staged = []                      # (tmp_path, new_name, original_name)
    for old, new in todo:
        src = os.path.join(folder, old)
        tmp = os.path.join(folder, f'.pdrename_{os.getpid()}_{len(staged)}.tmp')
        try:
            os.rename(src, tmp)
            staged.append((tmp, new, old))
        except OSError as e:
            errors.append(f'{old}: {e.strerror or e}')
    done = 0
    for tmp, new, old in staged:
        dst = os.path.join(folder, new)
        try:
            if os.path.exists(dst):
                raise OSError(None, 'target already exists')
            os.rename(tmp, dst)
            done += 1
        except OSError as e:
            errors.append(f'{new}: {e.strerror or e}')
            # put the file back under its ORIGINAL name — leaving it parked as
            # a .pdrename_*.tmp would look to the user like a deleted file
            try:
                os.rename(tmp, os.path.join(folder, old))
            except OSError:
                errors.append(f'{old}: could not be restored (left as {os.path.basename(tmp)})')
    return done, errors


# ── Internet speed test (v2.14) ────────────────────────────────────────
# Runs only when the user presses Start. What we learned probing the endpoint:
#  - Python's default User-Agent is refused (403), so we send our own;
#  - a single request much above ~60 MB is refused, so downloads are pulled in
#    25 MB pieces;
#  - it rate-limits per IP after heavy use, and in tiers: once limited, 5 MB
#    requests still pass while 10 MB ones get 429 and 15 MB ones 403. So the
#    test starts with 25 MB pieces (fewest round-trips, best accuracy) and drops
#    to 5 MB pieces if the big ones are refused, instead of failing outright;
#    only if even those are refused is it reported as "busy, try later";
#  - one stream already reached ~450 Mbps here, so two are plenty for home links.
SPEEDTEST_HOST = 'speed.cloudflare.com'


class SpeedTestError(Exception):
    """'busy' (rate-limited), 'network', 'cancelled' or 'http NNN'."""


class SpeedTest(threading.Thread):
    DOWN_SECS, UP_SECS = 6.0, 5.0
    WARMUP = 1.0                   # the first second is TCP ramp-up / socket-buffer fill
    DOWN_CAP, UP_CAP = 250_000_000, 40_000_000
    DOWN_CHUNK, UP_CHUNK = 25_000_000, 4_000_000
    SMALL_DOWN, SMALL_UP = 5_000_000, 1_000_000     # fallback when big pieces are refused
    STREAMS = 2

    def __init__(self, on_update):
        super().__init__(daemon=True, name='SpeedTest')
        self.on_update = on_update     # called from worker threads with a dict
        self.cancelled = False
        self.used = 0                  # bytes actually moved
        self.result = {}
        self.colo = ''                 # Cloudflare site that answered, e.g. 'ATH'
        self._down_chunk = self.DOWN_CHUNK
        self._up_chunk = self.UP_CHUNK

    @classmethod
    def max_mb(cls):
        return int(round((cls.DOWN_CAP + cls.UP_CAP) / 1e6, -1))

    def cancel(self):
        self.cancelled = True

    def _ua(self):
        return f'{DISPLAY_NAME}/{VERSION}'

    def _conn(self):
        return http.client.HTTPSConnection(SPEEDTEST_HOST, timeout=15)

    @staticmethod
    def _check(resp):
        if resp.status == 429:
            raise SpeedTestError('busy')
        if resp.status != 200:
            raise SpeedTestError(f'http {resp.status}')

    def _emit(self, **d):
        try:
            self.on_update(d)
        except Exception as _swallowed:
            _note('SpeedTest._emit', _swallowed)

    def _ping(self):
        """Median round-trip over a kept-alive connection (so the TLS handshake
        isn't counted), and jitter as the mean change between samples."""
        c = self._conn()
        rtts = []
        try:
            for i in range(9):
                if self.cancelled:
                    raise SpeedTestError('cancelled')
                t = time.perf_counter()
                c.request('GET', '/__down?bytes=0', headers={'User-Agent': self._ua()})
                r = c.getresponse()
                r.read()
                self._check(r)
                if not self.colo:
                    tail = (r.getheader('cf-ray') or '').rsplit('-', 1)[-1]
                    if len(tail) == 3 and tail.isalpha() and tail.isupper():
                        self.colo = tail
                if i:                                  # the first one opens the connection
                    rtts.append((time.perf_counter() - t) * 1000)
                self._emit(phase='ping', progress=i / 8)
        finally:
            c.close()
        med = sorted(rtts)[len(rtts) // 2]
        jit = sum(abs(a - b) for a, b in zip(rtts, rtts[1:])) / max(1, len(rtts) - 1)
        return med, jit

    def _transfer(self, up):
        secs = self.UP_SECS if up else self.DOWN_SECS
        cap = self.UP_CAP if up else self.DOWN_CAP
        lock = threading.Lock()
        st = {'bytes': 0, 'warm': 0, 'err': None, 'end': 0.0}
        t0 = time.perf_counter()
        warm_at, stop_at = t0 + self.WARMUP, t0 + secs

        def count(n):
            with lock:
                st['bytes'] += n
                if time.perf_counter() >= warm_at:
                    st['warm'] += n

        def done():
            return (self.cancelled or st['err'] is not None
                    or time.perf_counter() >= stop_at or st['bytes'] >= cap)

        def down_worker():
            c = self._conn()
            try:
                while not done():
                    chunk = self._down_chunk
                    c.request('GET', f'/__down?bytes={chunk}',
                              headers={'User-Agent': self._ua()})
                    r = c.getresponse()
                    if r.status in (403, 429) and chunk > self.SMALL_DOWN:
                        r.read()
                        self._down_chunk = self.SMALL_DOWN   # both streams switch
                        _note('SpeedTest.fallback', SpeedTestError(f'down {r.status} at {chunk}'))
                        continue
                    self._check(r)
                    while not done():
                        b = r.read(65536)
                        if not b:
                            break
                        count(len(b))
            except Exception as e:
                st['err'] = st['err'] or e
            finally:
                st['end'] = max(st['end'], time.perf_counter())
                c.close()

        def up_worker():
            block = b'\0' * 65536
            c = self._conn()
            try:
                while not done():
                    n = self._up_chunk
                    c.putrequest('POST', '/__up')
                    c.putheader('User-Agent', self._ua())
                    c.putheader('Content-Type', 'application/octet-stream')
                    c.putheader('Content-Length', str(n))
                    c.endheaders()
                    sent = 0
                    while sent < n and not done():
                        k = min(len(block), n - sent)
                        c.send(block[:k])
                        sent += k
                        count(k)
                    if sent < n:            # stopped mid-body: drop the connection
                        break
                    r = c.getresponse()
                    r.read()
                    if r.status in (403, 429) and n > self.SMALL_UP:
                        self._up_chunk = self.SMALL_UP
                        _note('SpeedTest.fallback', SpeedTestError(f'up {r.status} at {n}'))
                        continue
                    self._check(r)
            except Exception as e:
                st['err'] = st['err'] or e
            finally:
                st['end'] = max(st['end'], time.perf_counter())
                c.close()

        workers = [threading.Thread(target=up_worker if up else down_worker, daemon=True)
                   for _ in range(self.STREAMS)]
        for t in workers:
            t.start()
        phase = 'up' if up else 'down'
        while any(t.is_alive() for t in workers):
            time.sleep(0.25)
            now = time.perf_counter()
            with lock:
                b, w = st['bytes'], st['warm']
            live = (w * 8 / (now - warm_at) / 1e6 if now > warm_at + 0.25
                    else b * 8 / max(0.05, now - t0) / 1e6)
            self._emit(phase=phase, mbps=live, progress=min(1.0, (now - t0) / secs))
        end = st['end'] or time.perf_counter()
        self.used += st['bytes']
        err = st['err']
        if self.cancelled:
            raise SpeedTestError('cancelled')
        if err is not None and st['warm'] == 0:
            raise err if isinstance(err, SpeedTestError) else SpeedTestError('network')
        if err is not None:
            _note('SpeedTest._transfer', err)   # partial result is still usable
        span = end - warm_at
        if st['warm'] > 0 and span >= 0.5:
            return st['warm'] * 8 / span / 1e6
        # The data cap was reached inside (or right after) the warm-up second:
        # a very fast line. Measure the whole transfer instead - that slightly
        # under-reports, because it includes TCP ramp-up, but it is far closer
        # than the 0 the steady-state window would give.
        return st['bytes'] * 8 / max(0.1, end - t0) / 1e6

    def run(self):
        try:
            ping, jit = self._ping()
            self.result.update(ping=round(ping, 1), jitter=round(jit, 1))
            self._emit(phase='ping', progress=1.0, ping=ping, jitter=jit)
            self.result['down'] = round(self._transfer(up=False), 1)
            self._emit(phase='down', progress=1.0, mbps=self.result['down'])
            self.result['up'] = round(self._transfer(up=True), 1)
            self.result.update(used=self.used, ts=int(time.time()), colo=self.colo)
            self._emit(phase='done', result=dict(self.result))
        except SpeedTestError as e:
            self._emit(phase='error', error=str(e), used=self.used)
        except Exception as e:
            _note('SpeedTest.run', e)
            self._emit(phase='error', error='network', used=self.used)

# ── History & data-usage stores ────────────────────────────────────────
# Both are fed from one place (_HistoryStore's sampler thread) so the network
# counter is read exactly once per minute and the same delta feeds the graph
# and the usage totals — no double counting and no drift between them.

def _atomic_write(path, text):
    """Write text to path without leaving a truncated file behind if we die
    mid-write (the history file is rewritten on every compaction)."""
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        os.replace(tmp, path)
        return True
    except OSError:
        try: os.remove(tmp)
        except OSError: pass
        return False


class _UsageStore:
    """Per-day network totals, for the data-usage counter and the cap warning.

    Kept separate from the history graph because it must survive far longer
    (a monthly cap needs whole months) while the graph only keeps a week.
    """
    KEEP_DAYS = 400

    def __init__(self, path):
        self.path = path
        self.days = {}          # {'YYYY-MM-DD': [up_bytes, dn_bytes]}
        self._dirty = False
        self._load()

    def _load(self):
        try:
            with open(self.path, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError('not an object')
            days = data.get('days') or {}
            if isinstance(days, dict):
                for k, v in days.items():
                    if isinstance(v, list) and len(v) == 2:
                        self.days[k] = [int(v[0]), int(v[1])]
        except (OSError, ValueError):
            pass
        self._trim()

    def _trim(self):
        if len(self.days) <= self.KEEP_DAYS:
            return
        for k in sorted(self.days)[:-self.KEEP_DAYS]:
            self.days.pop(k, None)

    def add(self, up, dn):
        """Add bytes to today's bucket. Called once a minute."""
        if up <= 0 and dn <= 0:
            return
        key = time.strftime('%Y-%m-%d')
        cur = self.days.setdefault(key, [0, 0])
        cur[0] += int(up)
        cur[1] += int(dn)
        self._dirty = True

    def save(self, force=False):
        if not (self._dirty or force):
            return
        self._trim()
        if _atomic_write(self.path, json.dumps({'days': self.days})):
            self._dirty = False

    # ── queries ──
    def today(self):
        return tuple(self.days.get(time.strftime('%Y-%m-%d'), (0, 0)))

    def month(self):
        pre = time.strftime('%Y-%m-')
        up = dn = 0
        for k, v in self.days.items():
            if k.startswith(pre):
                up += v[0]; dn += v[1]
        return up, dn

    def recent_days(self, n):
        """[(date_str, up, dn)] for the last n calendar days, oldest first,
        including days with no traffic so a bar chart keeps its spacing."""
        out = []
        now = time.time()
        for i in range(n - 1, -1, -1):
            k = time.strftime('%Y-%m-%d', time.localtime(now - i * 86400))
            up, dn = self.days.get(k, (0, 0))
            out.append((k, up, dn))
        return out


class _HistoryStore(threading.Thread):
    """Rolling system history at one row per minute, persisted across restarts.

    Task Manager only remembers the last 60 seconds; this keeps a week, so
    "what was the PC doing while I was away?" is actually answerable. Rows are
    appended one line at a time (cheap) and the file is compacted on startup.
    """
    SAMPLE_SEC = 5          # live sampling cadence
    INTERVAL   = 60         # seconds per stored row
    KEEP_DAYS  = 7
    # A full process scan costs ~370 ms with ~300 processes, so it only runs
    # while the machine is already busy - exactly when a culprit is worth
    # naming. An idle PC never pays for it.
    CULPRIT_CPU = 70        # % machine-wide CPU in a 5 s sample
    CULPRIT_RAM = 85        # % RAM in use

    def __init__(self, path, usage, sample_fn):
        super().__init__(daemon=True, name='HistoryStore')
        self.path = path
        self.usage = usage
        self._sample_fn = sample_fn     # () -> (cpu, ram, gpu)  (gpu may be None)
        self.rows = []                  # [(ts, cpu, cpu_max, ram, gpu, up, dn)]
        self._stop = False
        self._acc = []                  # samples inside the current minute
        self._net_prev = None
        self._bucket = None             # epoch of the minute we're filling
        # {minute_ts: {'c': [name, cpu%], 'r': [name, MB]}}
        self.culprits = {}
        self._culprit_acc = {}          # worst offender inside the current minute
        self._proc_prev = None          # {pid: (name, cpu_seconds)} from the last scan
        self._proc_prev_t = 0.0
        self._ncpu = psutil.cpu_count() or 1
        self._load()
        self._load_culprits()

    # ── persistence ──
    def _load(self):
        cutoff = time.time() - self.KEEP_DAYS * 86400
        rows = []
        try:
            with open(self.path, 'r', encoding='utf-8-sig') as f:
                for line in f:
                    p = line.strip().split(',')
                    if len(p) != 7:
                        continue
                    try:
                        ts = int(p[0])
                    except ValueError:
                        continue
                    if ts < cutoff:
                        continue
                    try:
                        rows.append((ts, int(p[1]), int(p[2]), int(p[3]),
                                     int(p[4]), int(p[5]), int(p[6])))
                    except ValueError:
                        continue
        except OSError:
            pass
        rows.sort()
        self.rows = rows
        # compact: the file may still hold weeks of rows we just dropped
        self._rewrite()

    def _rewrite(self):
        _atomic_write(self.path,
                      ''.join(','.join(str(v) for v in r) + '\n' for r in self.rows))

    def _append(self, row):
        self.rows.append(row)
        cutoff = time.time() - self.KEEP_DAYS * 86400
        if self.rows[0][0] < cutoff:
            self.rows = [r for r in self.rows if r[0] >= cutoff]
            self._rewrite()
            return
        try:
            with open(self.path, 'a', encoding='utf-8', newline='') as f:
                f.write(','.join(str(v) for v in row) + '\n')
        except OSError:
            pass

    # ── sampling ──
    def _net_delta(self):
        """Bytes since the previous read, plus whether that covered roughly one
        minute. A counter that went backwards means a reboot or an adapter
        reset, so the current value IS the delta."""
        try:
            c = psutil.net_io_counters()
            cur = (c.bytes_sent, c.bytes_recv)
        except Exception as _swallowed:
            _note('_HistoryStore._net_delta', _swallowed)
            return 0, 0, False
        prev, self._net_prev = self._net_prev, cur
        if prev is None:
            return 0, 0, False
        up = cur[0] - prev[0]
        dn = cur[1] - prev[1]
        if up < 0 or dn < 0:            # counters reset
            up, dn = max(cur[0], 0), max(cur[1], 0)
        return up, dn, True

    # ── spike culprits ──
    def _culprits_path(self):
        return os.path.join(os.path.dirname(self.path), 'culprits.json')

    def _load_culprits(self):
        cutoff = time.time() - self.KEEP_DAYS * 86400
        try:
            with open(self._culprits_path(), 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        for k, v in data.items():
            try:
                ts = int(k)
            except (TypeError, ValueError):
                continue
            if ts < cutoff or not isinstance(v, dict):
                continue
            rec = {}
            for kind in ('c', 'r'):
                x = v.get(kind)
                if (isinstance(x, list) and len(x) == 2 and isinstance(x[0], str)
                        and isinstance(x[1], (int, float))):
                    rec[kind] = [x[0][:64], x[1]]
            if rec:
                self.culprits[ts] = rec

    def _save_culprits(self):
        cutoff = time.time() - self.KEEP_DAYS * 86400
        for ts in [t for t in self.culprits if t < cutoff]:
            self.culprits.pop(ts, None)
        _atomic_write(self._culprits_path(),
                      json.dumps({str(k): v for k, v in self.culprits.items()}))

    def _sample_procs(self, cpu_high, ram_high, cpu_now=0.0):
        """One process scan: CPU% from the change in each process's CPU time
        since the previous scan (psutil's per-process percent needs a baseline
        call per object, which a fresh scan doesn't have), RAM from its
        resident size. Only the single worst offender per minute is kept."""
        now = time.monotonic()
        snap = {}
        top_ram = None
        for p in psutil.process_iter(['name', 'cpu_times', 'memory_info']):
            try:
                name = p.info.get('name') or ''
                if not name or p.pid == 0 or name in ('System Idle Process', 'Idle'):
                    continue
                ct = p.info.get('cpu_times')
                if ct is not None:
                    snap[p.pid] = (name, ct.user + ct.system)
                mi = p.info.get('memory_info')
                if mi is not None and (top_ram is None or mi.rss > top_ram[1]):
                    top_ram = (name, mi.rss)
            except Exception as _swallowed:
                _note('_HistoryStore._sample_procs', _swallowed)
        prev, prev_t = self._proc_prev, self._proc_prev_t
        self._proc_prev, self._proc_prev_t = snap, now
        acc = self._culprit_acc
        if cpu_high and prev and 0 < now - prev_t < 30:
            dt = now - prev_t
            best = None
            for pid, (name, cpu_s) in snap.items():
                old = prev.get(pid)
                if old is None or old[0] != name:      # new process, or pid reused
                    continue
                pct = (cpu_s - old[1]) / dt / self._ncpu * 100.0
                if best is None or pct > best[1]:
                    best = (name, pct)
            # Name it only if it carries a real share of the load: an absolute
            # floor would hide the culprit on many-core CPUs, where one pegged
            # core is ~3% of a 32-thread machine.
            floor = max(1.0, 0.2 * cpu_now)
            if best and best[1] >= floor and (acc.get('c') is None or best[1] > acc['c'][1]):
                acc['c'] = [best[0], int(round(min(best[1], 100)))]
        if ram_high and top_ram:
            mb = int(round(top_ram[1] / 1048576))
            if acc.get('r') is None or mb > acc['r'][1]:
                acc['r'] = [top_ram[0], mb]

    def culprit_at(self, ts):
        return self.culprits.get(int(ts))

    def _flush(self, bucket_ts):
        acc, self._acc = self._acc, []
        culprit, self._culprit_acc = self._culprit_acc, {}
        if culprit:
            self.culprits[int(bucket_ts)] = culprit
            try:
                self._save_culprits()
            except Exception as _swallowed:
                _note('_HistoryStore._flush', _swallowed)
        up, dn, ok = self._net_delta()
        # Totals are credited even when the app was closed for a while (that
        # traffic really did happen); the graph is not, because drawing hours
        # of accumulated bytes as one minute would be a fake spike.
        if ok:
            self.usage.add(up, dn)
        gap = ok and (time.time() - bucket_ts) < self.INTERVAL * 3
        if not gap:
            up = dn = 0
        if not acc:
            return
        cpus = [a[0] for a in acc if a[0] is not None]
        rams = [a[1] for a in acc if a[1] is not None]
        gpus = [a[2] for a in acc if a[2] is not None]
        row = (int(bucket_ts),
               int(round(sum(cpus) / len(cpus))) if cpus else 0,
               int(round(max(cpus))) if cpus else 0,
               int(round(sum(rams) / len(rams))) if rams else 0,
               int(round(sum(gpus) / len(gpus))) if gpus else -1,
               int(up), int(dn))
        self._append(row)
        self.usage.save()

    def run(self):
        self._net_delta()               # prime the counter baseline
        self._bucket = int(time.time() // self.INTERVAL) * self.INTERVAL
        while not self._stop:
            sample = None
            try:
                sample = self._sample_fn()
                self._acc.append(sample)
            except Exception as _swallowed:
                _note('_HistoryStore.run', _swallowed)
            if sample:
                cpu, ram = sample[0], sample[1]
                cpu_high = cpu is not None and cpu >= self.CULPRIT_CPU
                ram_high = ram is not None and ram >= self.CULPRIT_RAM
                if cpu_high or ram_high:
                    try:
                        self._sample_procs(cpu_high, ram_high, cpu or 0.0)
                    except Exception as _swallowed:
                        _note('_HistoryStore._sample_procs', _swallowed)
                else:
                    self._proc_prev = None      # a stale baseline would skew the next spike
            now = time.time()
            b = int(now // self.INTERVAL) * self.INTERVAL
            if b != self._bucket:
                try:
                    self._flush(self._bucket)
                except Exception as _swallowed:
                    _note('_HistoryStore.run', _swallowed)
                self._bucket = b
            for _ in range(self.SAMPLE_SEC * 4):
                if self._stop:
                    return
                time.sleep(0.25)

    def stop(self):
        self._stop = True
        try:
            self.usage.save(force=True)
        except Exception as _swallowed:
            _note('_HistoryStore.stop', _swallowed)

    # ── queries ──
    def since(self, seconds):
        cutoff = time.time() - seconds
        return [r for r in self.rows if r[0] >= cutoff]


# ── Background slow-hardware poller ───────────────────────────────────
# Typed once at import: GetCurrentProcess returns a 64-bit HANDLE, and
# without argtypes ctypes truncates it to 32 bits, so the call silently
# fails (returns 0) on 64-bit Windows.
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_k32.GetCurrentProcess.restype = ctypes.c_void_p
_k32.GetCurrentProcess.argtypes = []
_k32.SetProcessWorkingSetSize.restype = ctypes.c_int
_k32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p,
                                          ctypes.c_size_t, ctypes.c_size_t]

def _trim_working_set():
    """Ask Windows to trim this process's working set.

    A taskbar widget touches only a small slice of its memory after
    startup: import-time data, Tk/Tcl internals and (when loaded) the .NET
    metadata are read once and then sit cold in RAM for the rest of the
    session. Passing (-1, -1) to SetProcessWorkingSetSize tells the memory
    manager those cold pages can be reclaimed; the hot ~20 MB the widget
    actually ticks on stays resident, and anything genuinely needed again
    is faulted straight back. This lowers the physical RAM held (what Task
    Manager shows), not the process's committed size.
    """
    try:
        _k32.SetProcessWorkingSetSize(_k32.GetCurrentProcess(),
                                      ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception as _swallowed:
        _note('_trim_working_set', _swallowed)

def _ui_pump(widget, inbox, busy, poll_ms=100):
    """Run the callables worker threads put on `inbox`, on the Tk thread.

    A worker must never call Tk itself - not even after(0, ...). On Windows,
    Tcl gives every thread that calls into it a condition-variable Event and
    frees it only for threads Tcl created, so each short-lived worker left
    one kernel Event handle behind for good (Settings -> System leaked one
    per open). Instead the Tk side polls, and only while busy() is true or
    work is still queued; it stops once `widget` is destroyed.
    """
    def tick():
        try:
            if not widget.winfo_exists():
                return
        except Exception:
            return
        while True:
            try:
                fn = inbox.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as _swallowed:
                _note('_ui_pump', _swallowed)
        # busy() is read after draining: if the worker has finished, all it
        # ever queued is already visible, so nothing can be stranded
        if busy() or not inbox.empty():
            widget.after(poll_ms, tick)
    widget.after(poll_ms, tick)

class _NetSampler(threading.Thread):
    """Samples the network counters off the UI thread.

    psutil.net_io_counters() walks every adapter the OS knows about - VPN
    tunnels, Hyper-V switches, loopback filters - and costs ~5 ms per call on
    a typical desktop, 100x more than the disk or memory counters. On the UI
    thread that was 80% of each refresh. Here it runs at the refresh
    interval the user picked, and the rate is divided by the time that
    really elapsed, not the nominal interval, so a late tick can't inflate it.
    """
    def __init__(self, get_interval_ms):
        super().__init__(daemon=True, name='NetSampler')
        self._interval = get_interval_ms
        self.up_bps = 0.0          # bytes per second, last sample
        self.dn_bps = 0.0
        self.session_up = 0        # bytes since PulseDeck started
        self.session_dn = 0
        self.total_up = 0          # OS counters (since boot)
        self.total_dn = 0
        self._stop = False

    def run(self):
        try:
            c = psutil.net_io_counters()
            prev = (c.bytes_sent, c.bytes_recv)
        except Exception:
            prev = None
        prev_t = time.monotonic()
        while not self._stop:
            try:
                wait = max(0.25, min(5.0, (self._interval() or 1000) / 1000.0))
            except Exception:
                wait = 1.0
            time.sleep(wait)
            try:
                c = psutil.net_io_counters()
            except Exception as _swallowed:
                _note('_NetSampler.run', _swallowed)
                continue
            now = time.monotonic()
            cur = (c.bytes_sent, c.bytes_recv)
            self.total_up, self.total_dn = cur
            if prev is not None:
                up, dn = cur[0] - prev[0], cur[1] - prev[1]
                if up >= 0 and dn >= 0:        # negative = counter reset
                    dt = max(0.05, now - prev_t)
                    self.up_bps, self.dn_bps = up / dt, dn / dt
                    self.session_up += up
                    self.session_dn += dn
            prev, prev_t = cur, now

    def stop(self):
        self._stop = True


# ── ICMP echo without ping.exe (v2.15) ────────────────────────────────
# iphlpapi's IcmpSendEcho is what ping.exe itself calls: no admin rights, no
# process to spawn (~12 ms each), and the result isn't localized text that
# has to be parsed. One probe costs ~1.5 ms of a background thread.
_iphlp = ctypes.WinDLL('iphlpapi')
_iphlp.IcmpCreateFile.restype = ctypes.c_void_p
_iphlp.IcmpCreateFile.argtypes = []
_iphlp.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
_iphlp.IcmpSendEcho.restype = ctypes.c_ulong
_iphlp.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p,
                                ctypes.c_ushort, ctypes.c_void_p, ctypes.c_void_p,
                                ctypes.c_ulong, ctypes.c_ulong]
_INVALID_HANDLE = (1 << (8 * ctypes.sizeof(ctypes.c_void_p))) - 1

class _ICMP_ECHO_REPLY(ctypes.Structure):
    _fields_ = [('Address', ctypes.c_ulong), ('Status', ctypes.c_ulong),
                ('RoundTripTime', ctypes.c_ulong), ('DataSize', ctypes.c_ushort),
                ('Reserved', ctypes.c_ushort), ('Data', ctypes.c_void_p),
                ('Ttl', ctypes.c_ubyte), ('Tos', ctypes.c_ubyte),
                ('Flags', ctypes.c_ubyte), ('OptionsSize', ctypes.c_ubyte),
                ('OptionsData', ctypes.c_void_p)]

class _Pinger:
    """One ICMP handle; use it from a single thread."""
    PAYLOAD = b'PulseDeck'

    def __init__(self):
        self._h = _iphlp.IcmpCreateFile()
        if self._h == _INVALID_HANDLE:
            self._h = None
        self._buf = ctypes.create_string_buffer(
            ctypes.sizeof(_ICMP_ECHO_REPLY) + len(self.PAYLOAD) + 64)

    def ping(self, ip, timeout_ms=1000):
        """Round trip in ms (whole ms; 0 on a LAN), or None for no reply."""
        if not self._h:
            return None
        addr = int.from_bytes(socket.inet_aton(ip), 'little')
        n = _iphlp.IcmpSendEcho(self._h, addr, self.PAYLOAD, len(self.PAYLOAD), None,
                                self._buf, len(self._buf), timeout_ms)
        if not n:
            return None
        r = _ICMP_ECHO_REPLY.from_buffer(self._buf)
        return float(r.RoundTripTime) if r.Status == 0 else None

    def close(self):
        if self._h:
            _iphlp.IcmpCloseHandle(self._h)
            self._h = None

def _tcp_rtt(ip, port=443, timeout=1.0):
    """Time a TCP handshake - the stand-in for ping on networks that drop
    ICMP. Nothing is sent; the connection is closed straight away."""
    t = time.perf_counter()
    try:
        s = socket.create_connection((ip, port), timeout=timeout)
    except OSError:
        return None
    rtt = (time.perf_counter() - t) * 1000.0
    try:
        s.close()
    except OSError:
        pass
    return rtt

def _has_route(ip='1.1.1.1'):
    """Is there any route to the internet at all? A routing-table lookup, no
    traffic: False means the cable is out or Wi-Fi is off, not that the ISP
    is down."""
    try:
        idx = ctypes.c_ulong()
        dest = ctypes.c_ulong(int.from_bytes(socket.inet_aton(ip), 'little'))
        return ctypes.windll.iphlpapi.GetBestInterface(dest, ctypes.byref(idx)) == 0
    except Exception as _swallowed:
        _note('_has_route', _swallowed)
        return True

# ── Connection monitor: ping, jitter, packet loss, outages (v2.15) ─────
class _ConnMonitor(threading.Thread):
    """Pings 1.1.1.1 every few seconds and keeps what a speed test can't
    tell you: how steady the line is (packet loss, jitter) and when it
    dropped out and for how long.

    A probe that gets no reply from 1.1.1.1 tries 8.8.8.8 before it counts
    the line as unreachable, so one provider having a bad minute isn't an
    outage. An outage needs DOWN_AFTER unanswered probes in a row (~9 s);
    it is attributed to the local network when there is no route at all.
    """
    PROBE_SEC   = 3.0
    TARGETS     = ('1.1.1.1', '8.8.8.8')
    DOWN_AFTER  = 3
    START_GRACE = 20        # s: at boot/launch the network may still be coming up
    WAKE_GRACE  = 45        # s: after sleep, Wi-Fi takes a while to reconnect
    KEEP_DAYS   = 7         # per-minute quality rows
    OUTAGE_DAYS = 30

    def __init__(self, dirpath):
        super().__init__(daemon=True, name='ConnMonitor')
        from collections import deque
        self.qpath = os.path.join(dirpath, 'netquality.csv')
        self.opath = os.path.join(dirpath, 'outages.json')
        self._halt = threading.Event()
        self.recent = deque(maxlen=100)     # ~5 min of probes: rtt ms | None
        self.ping_ms = None
        self.jitter_ms = None
        self.loss_pct = None
        self.online = None                  # None until the first probe
        self.down_since = None              # wall time an ongoing outage began
        self.down_cause = None              # 'net' | 'local'
        self.mode = 'icmp'                  # 'tcp' where ICMP is blocked
        self.rows = []                      # [(minute_ts, avg_ms|-1, loss‰, probes)]
        self.outages = []                   # [{'s': ts, 'e': ts, 'c': 'net'|'local'}]
        self._min = None
        self._macc = [0, 0, 0.0]            # probes, lost, rtt sum - current minute
        self._fails = 0
        self._first_fail = None
        self._primary = 0
        self._swap_votes = 0
        self._icmp_seen = False
        self._probes = 0
        self._grace_until = time.time() + self.START_GRACE
        self._pinger = None
        self._load()

    # ── persistence ──
    def _load(self):
        cutoff = time.time() - self.KEEP_DAYS * 86400
        rows = []
        try:
            with open(self.qpath, 'r', encoding='utf-8-sig') as f:
                for line in f:
                    p = line.strip().split(',')
                    if len(p) != 4:
                        continue
                    try:
                        r = tuple(int(x) for x in p)
                    except ValueError:
                        continue
                    if r[0] >= cutoff:
                        rows.append(r)
        except OSError:
            pass
        rows.sort()
        self.rows = rows
        if rows:
            try:
                _atomic_write(self.qpath, ''.join(','.join(str(v) for v in r) + '\n'
                                                  for r in rows))
            except Exception as _swallowed:
                _note('_ConnMonitor._load', _swallowed)
        ocut = time.time() - self.OUTAGE_DAYS * 86400
        try:
            with open(self.opath, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = []
        if isinstance(data, list):
            for o in data:
                if (isinstance(o, dict) and isinstance(o.get('s'), (int, float))
                        and isinstance(o.get('e'), (int, float)) and o['e'] >= o['s']
                        and o['e'] >= ocut):
                    self.outages.append({'s': int(o['s']), 'e': int(o['e']),
                                         'c': 'local' if o.get('c') == 'local' else 'net'})
        self.outages.sort(key=lambda o: o['s'])

    def _save_outages(self):
        ocut = time.time() - self.OUTAGE_DAYS * 86400
        self.outages = [o for o in self.outages if o['e'] >= ocut]
        _atomic_write(self.opath, json.dumps(self.outages))

    def _flush_minute(self):
        n, lost, rsum = self._macc
        self._macc = [0, 0, 0.0]
        if not n or self._min is None:
            return
        ok = n - lost
        row = (int(self._min), int(round(rsum / ok)) if ok else -1,
               int(round(1000.0 * lost / n)), n)
        self.rows.append(row)
        cutoff = time.time() - self.KEEP_DAYS * 86400
        if self.rows[0][0] < cutoff:
            self.rows = [r for r in self.rows if r[0] >= cutoff]
            _atomic_write(self.qpath, ''.join(','.join(str(v) for v in r) + '\n'
                                              for r in self.rows))
            return
        try:
            with open(self.qpath, 'a', encoding='utf-8', newline='') as f:
                f.write(','.join(str(v) for v in row) + '\n')
        except OSError:
            pass

    # ── probing ──
    def _probe(self):
        """(rtt_ms or None, reached_anything)"""
        p = self.TARGETS[self._primary]
        other = self.TARGETS[1 - self._primary]
        if self.mode == 'tcp':
            rtt = _tcp_rtt(p)
            return rtt, rtt is not None or _tcp_rtt(other) is not None
        rtt = self._pinger.ping(p)
        if rtt is not None:
            self._icmp_seen = True
            self._swap_votes = 0
            return rtt, True
        if self._pinger.ping(other) is not None:
            self._icmp_seen = True
            self._swap_votes += 1
            if self._swap_votes >= 5:       # the primary keeps failing, the other answers
                self._primary = 1 - self._primary
                self._swap_votes = 0
            return None, True
        # Never a single ICMP reply: some networks (offices, hotels) block
        # ping - time a TCP handshake instead so they don't read as offline.
        if not self._icmp_seen and self._probes >= 2:
            t = _tcp_rtt(p)
            if t is not None:
                self.mode = 'tcp'
                return t, True
        return None, False

    def _record(self, ts, rtt, reached):
        if not reached and ts < self._grace_until:
            # starting up or waking from sleep: not the line's fault
            if self._fails == 0:
                self._first_fail = ts
            self._fails += 1
            if self._fails >= self.DOWN_AFTER:
                self.online = False
            return
        self.recent.append(rtt)
        n = len(self.recent)
        ok = [r for r in self.recent if r is not None]
        self.loss_pct = 100.0 * (n - len(ok)) / n
        if rtt is not None:
            self.ping_ms = rtt
        tail = [r for r in list(self.recent)[-21:] if r is not None]
        self.jitter_ms = (sum(abs(a - b) for a, b in zip(tail, tail[1:])) / (len(tail) - 1)
                          if len(tail) > 1 else None)
        m = int(ts // 60) * 60
        if self._min is None:
            self._min = m
        elif m != self._min:
            self._flush_minute()
            self._min = m
        a = self._macc
        a[0] += 1
        if rtt is None:
            a[1] += 1
        else:
            a[2] += rtt
        if reached:
            if self.down_since is not None:
                self._end_outage(ts)
            self._fails = 0
            self.online = True
            return
        if self._fails == 0:
            self._first_fail = ts
        self._fails += 1
        if self._fails >= self.DOWN_AFTER:
            self.online = False
            if self.down_since is None:
                self.down_since = max(self._first_fail, self._grace_until)
                self.down_cause = 'net' if _has_route() else 'local'

    def _end_outage(self, ts):
        if self.down_since is None:
            return
        self.outages.append({'s': int(self.down_since), 'e': int(max(ts, self.down_since)),
                             'c': self.down_cause or 'net'})
        self.down_since = None
        self.down_cause = None
        try:
            self._save_outages()
        except Exception as _swallowed:
            _note('_ConnMonitor._end_outage', _swallowed)

    def run(self):
        self._pinger = _Pinger()
        last = time.time()
        try:
            while not self._halt.is_set():
                t0 = time.time()
                if t0 - last > self.PROBE_SEC * 6:
                    # The PC slept (or the clock jumped): whatever happened
                    # meanwhile wasn't measured, so close any open outage at
                    # the last moment we know about and start fresh.
                    self._end_outage(last)
                    self._fails = 0
                    self.online = None
                    self._grace_until = t0 + self.WAKE_GRACE
                last = t0
                try:
                    rtt, reached = self._probe()
                except Exception as e:
                    _note('_ConnMonitor._probe', e)
                    rtt, reached = None, False
                self._probes += 1
                try:
                    self._record(t0, rtt, reached)
                except Exception as e:
                    _note('_ConnMonitor._record', e)
                self._halt.wait(max(0.2, self.PROBE_SEC - (time.time() - t0)))
        finally:
            try:
                self._flush_minute()
                if self.down_since is not None:     # quitting mid-outage
                    self._end_outage(time.time())
            except Exception as _swallowed:
                _note('_ConnMonitor.run', _swallowed)
            self._pinger.close()

    def stop(self):
        self._halt.set()

    # ── queries (UI thread) ──
    def quality_since(self, seconds):
        cutoff = time.time() - seconds
        return [r for r in list(self.rows) if r[0] >= cutoff]

    def outages_since(self, seconds):
        cutoff = time.time() - seconds
        out = [o for o in list(self.outages) if o['e'] >= cutoff]
        if self.down_since is not None:
            out.append({'s': int(self.down_since), 'e': None, 'c': self.down_cause or 'net'})
        return out

# ── Wi-Fi details through the WLAN API (v2.15) ─────────────────────────
# Replaces parsing `netsh wlan show interfaces` once a second (a process
# launch each time, in the display language). Since Windows 11 24H2 the
# network NAME (SSID) is location data: without location access for desktop
# apps Windows withholds it, and the rest still works.
class _GUID(ctypes.Structure):
    _fields_ = [('Data1', ctypes.c_ulong), ('Data2', ctypes.c_ushort),
                ('Data3', ctypes.c_ushort), ('Data4', ctypes.c_ubyte * 8)]

class _WLAN_INTERFACE_INFO(ctypes.Structure):
    _fields_ = [('InterfaceGuid', _GUID), ('strInterfaceDescription', ctypes.c_wchar * 256),
                ('isState', ctypes.c_int)]

class _WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
    _fields_ = [('dwNumberOfItems', ctypes.c_ulong), ('dwIndex', ctypes.c_ulong),
                ('InterfaceInfo', _WLAN_INTERFACE_INFO * 1)]

class _DOT11_SSID(ctypes.Structure):
    _fields_ = [('uSSIDLength', ctypes.c_ulong), ('ucSSID', ctypes.c_ubyte * 32)]

class _WLAN_ASSOCIATION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [('dot11Ssid', _DOT11_SSID), ('dot11BssType', ctypes.c_int),
                ('dot11Bssid', ctypes.c_ubyte * 6), ('dot11PhyType', ctypes.c_int),
                ('uDot11PhyIndex', ctypes.c_ulong), ('wlanSignalQuality', ctypes.c_ulong),
                ('ulRxRate', ctypes.c_ulong), ('ulTxRate', ctypes.c_ulong)]

class _WLAN_SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [('bSecurityEnabled', ctypes.c_int), ('bOneXEnabled', ctypes.c_int),
                ('dot11AuthAlgorithm', ctypes.c_int), ('dot11CipherAlgorithm', ctypes.c_int)]

class _WLAN_CONNECTION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [('isState', ctypes.c_int), ('wlanConnectionMode', ctypes.c_int),
                ('strProfileName', ctypes.c_wchar * 256),
                ('wlanAssociationAttributes', _WLAN_ASSOCIATION_ATTRIBUTES),
                ('wlanSecurityAttributes', _WLAN_SECURITY_ATTRIBUTES)]

class _WLAN_RATE_SET(ctypes.Structure):
    _fields_ = [('uRateSetLength', ctypes.c_ulong), ('usRateSet', ctypes.c_ushort * 126)]

class _WLAN_BSS_ENTRY(ctypes.Structure):
    _fields_ = [('dot11Ssid', _DOT11_SSID), ('uPhyId', ctypes.c_ulong),
                ('dot11Bssid', ctypes.c_ubyte * 6), ('dot11BssType', ctypes.c_int),
                ('dot11BssPhyType', ctypes.c_int), ('lRssi', ctypes.c_long),
                ('uLinkQuality', ctypes.c_ulong), ('bInRegDomain', ctypes.c_ubyte),
                ('usBeaconPeriod', ctypes.c_ushort), ('ullTimestamp', ctypes.c_ulonglong),
                ('ullHostTimestamp', ctypes.c_ulonglong),
                ('usCapabilityInformation', ctypes.c_ushort),
                ('ulChCenterFrequency', ctypes.c_ulong), ('wlanRateSet', _WLAN_RATE_SET),
                ('ulIeOffset', ctypes.c_ulong), ('ulIeSize', ctypes.c_ulong)]

class _WLAN_BSS_LIST(ctypes.Structure):
    _fields_ = [('dwTotalSize', ctypes.c_ulong), ('dwNumberOfItems', ctypes.c_ulong),
                ('wlanBssEntries', _WLAN_BSS_ENTRY * 1)]

_WIFI_GEN = {7: 'Wi-Fi 4', 8: 'Wi-Fi 5', 10: 'Wi-Fi 6', 11: 'Wi-Fi 7',
             4: '802.11a', 5: '802.11b', 6: '802.11g'}

def _wifi_band(mhz):
    """(band label, channel) from a centre frequency in MHz."""
    if 2400 <= mhz <= 2500:
        return '2.4 GHz', (14 if mhz == 2484 else (mhz - 2407) // 5)
    if 5150 <= mhz < 5925:
        return '5 GHz', (mhz - 5000) // 5
    if 5925 <= mhz <= 7125:
        return '6 GHz', (mhz - 5950) // 5
    return None, None

class _Wlan:
    """Current Wi-Fi connection via wlanapi. read() -> dict | None."""
    OP_CURRENT_CONNECTION = 7
    OP_RSSI = 0x10000102
    STATE_CONNECTED = 1

    def __init__(self):
        self.ok = False
        self._freq = {}                     # bssid -> MHz (a BSS doesn't move)
        try:
            api = ctypes.WinDLL('wlanapi')
        except OSError:
            return
        api.WlanOpenHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p,
                                       ctypes.POINTER(ctypes.c_ulong),
                                       ctypes.POINTER(ctypes.c_void_p)]
        api.WlanCloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        api.WlanEnumInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.POINTER(ctypes.POINTER(_WLAN_INTERFACE_INFO_LIST))]
        api.WlanQueryInterface.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.c_int,
                                           ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong),
                                           ctypes.POINTER(ctypes.c_void_p),
                                           ctypes.POINTER(ctypes.c_int)]
        api.WlanGetNetworkBssList.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID),
                                              ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                              ctypes.c_void_p,
                                              ctypes.POINTER(ctypes.POINTER(_WLAN_BSS_LIST))]
        api.WlanFreeMemory.argtypes = [ctypes.c_void_p]
        self.api = api
        self.h = ctypes.c_void_p()
        ver = ctypes.c_ulong()
        # 1062 (service not running) on PCs without Wi-Fi: ok stays False
        self.ok = api.WlanOpenHandle(2, None, ctypes.byref(ver), ctypes.byref(self.h)) == 0

    def _query(self, guid, opcode):
        size = ctypes.c_ulong()
        data = ctypes.c_void_p()
        vt = ctypes.c_int()
        rc = self.api.WlanQueryInterface(self.h, ctypes.byref(guid), opcode, None,
                                         ctypes.byref(size), ctypes.byref(data), ctypes.byref(vt))
        return rc, data

    def _frequency(self, guid, bssid):
        if bssid in self._freq:
            return self._freq[bssid]
        lst = ctypes.POINTER(_WLAN_BSS_LIST)()
        mhz = None
        # NULL SSID + dot11_BSS_type_any: the cached scan list, no new scan
        if self.api.WlanGetNetworkBssList(self.h, ctypes.byref(guid), None, 3, 0, None,
                                          ctypes.byref(lst)) == 0 and lst:
            try:
                n = lst.contents.dwNumberOfItems
                arr = ctypes.cast(ctypes.addressof(lst.contents.wlanBssEntries),
                                  ctypes.POINTER(_WLAN_BSS_ENTRY))
                for i in range(n):
                    if bytes(arr[i].dot11Bssid) == bssid:
                        mhz = arr[i].ulChCenterFrequency // 1000
                        break
            finally:
                self.api.WlanFreeMemory(lst)
        if mhz:
            self._freq[bssid] = mhz
        return mhz

    def read(self):
        if not self.ok:
            return None
        lst = ctypes.POINTER(_WLAN_INTERFACE_INFO_LIST)()
        if self.api.WlanEnumInterfaces(self.h, None, ctypes.byref(lst)) != 0 or not lst:
            return None
        try:
            n = lst.contents.dwNumberOfItems
            arr = ctypes.cast(ctypes.addressof(lst.contents.InterfaceInfo),
                              ctypes.POINTER(_WLAN_INTERFACE_INFO))
            guid = None
            for i in range(n):
                if arr[i].isState == self.STATE_CONNECTED:
                    guid = _GUID.from_buffer_copy(arr[i].InterfaceGuid)
                    break
        finally:
            self.api.WlanFreeMemory(lst)
        if guid is None:
            return None
        info = {'signal': None, 'rssi': None, 'ssid': None, 'hidden': False,
                'band': None, 'channel': None, 'gen': None, 'rx': None, 'tx': None}
        rc, data = self._query(guid, self.OP_CURRENT_CONNECTION)
        if rc == 0 and data:
            try:
                ca = _WLAN_CONNECTION_ATTRIBUTES.from_address(data.value)
                aa = ca.wlanAssociationAttributes
                info['signal'] = int(aa.wlanSignalQuality)
                info['rx'] = aa.ulRxRate // 1000          # kbps -> Mbps
                info['tx'] = aa.ulTxRate // 1000
                info['gen'] = _WIFI_GEN.get(aa.dot11PhyType)
                ln = min(int(aa.dot11Ssid.uSSIDLength), 32)
                if ln:
                    info['ssid'] = bytes(aa.dot11Ssid.ucSSID[:ln]).decode('utf-8', 'replace')
                bssid = bytes(aa.dot11Bssid)
                if any(bssid):
                    mhz = self._frequency(guid, bssid)
                    if mhz:
                        info['band'], info['channel'] = _wifi_band(mhz)
            finally:
                self.api.WlanFreeMemory(data)
        if info['ssid'] is None:
            info['hidden'] = True          # location access off (24H2+)
        rc, data = self._query(guid, self.OP_RSSI)
        if rc == 0 and data:
            try:
                info['rssi'] = ctypes.c_long.from_address(data.value).value
            finally:
                self.api.WlanFreeMemory(data)
        if info['signal'] is None and info['rssi'] is not None:
            # same mapping Windows uses: -100 dBm = 0 %, -50 dBm = 100 %
            info['signal'] = max(0, min(100, 2 * (info['rssi'] + 100)))
        return info

    def close(self):
        if self.ok:
            try:
                self.api.WlanCloseHandle(self.h, None)
            except Exception as _swallowed:
                _note('_Wlan.close', _swallowed)
            self.ok = False

# ── Battery health from Windows' own battery report (v2.15) ────────────
def battery_report():
    """{'batteries': [...], 'history': [(date, full, design, cycles)]}.

    powercfg /batteryreport works without admin rights (the root/wmi
    battery classes often refuse a standard user) and is what Windows itself
    uses; its XML form is stable and not localized. Capacities are mWh
    unless the battery only reports relative values."""
    import tempfile, shutil
    import xml.etree.ElementTree as ET
    d = tempfile.mkdtemp(prefix='pulsedeck-batt-')
    out = os.path.join(d, 'battery.xml')
    try:
        subprocess.run([_sys32('powercfg.exe'), '/batteryreport', '/xml', '/output', out],
                       capture_output=True, timeout=40, startupinfo=_silent_startupinfo())
        root = ET.parse(out).getroot()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return _parse_battery_report(root)

def _parse_battery_report(root):
    def ln(tag):
        return tag.rsplit('}', 1)[-1]

    def num(x):
        try:
            return int(float(x))
        except (TypeError, ValueError):
            return None

    bats = []
    for el in root.iter():
        if ln(el.tag) != 'Battery':
            continue
        f = {ln(c.tag): (c.text or '').strip() for c in el}
        bats.append({'id': f.get('Id', ''), 'maker': f.get('Manufacturer', ''),
                     'chem': f.get('Chemistry', ''),
                     'design': num(f.get('DesignCapacity')),
                     'full': num(f.get('FullChargeCapacity')),
                     'cycles': num(f.get('CycleCount')),
                     'relative': f.get('RelativeCapacity') == '1'})
    hist = []
    for el in root.iter():
        if ln(el.tag) != 'HistoryEntry':
            continue
        a = {ln(k): v for k, v in el.attrib.items()}
        design, full = num(a.get('DesignCapacity')), num(a.get('FullChargeCapacity'))
        if design and full:
            hist.append((a.get('LocalStartDate', '')[:10], full, design, num(a.get('CycleCount'))))
    return {'batteries': bats, 'history': hist}

def _downloads_dir():
    """The user's Downloads folder (a real folder even inside the Store
    container, unlike AppData, so a browser can open what we put there)."""
    try:
        g = _GUID(0x374DE290, 0x123F, 0x4565,
                  (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None,
                                                      ctypes.byref(p)) == 0:
            path = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            if path and os.path.isdir(path):
                return path
    except Exception as _swallowed:
        _note('_downloads_dir', _swallowed)
    return os.path.join(os.path.expanduser('~'), 'Downloads')

# ── What's filling the disk? (v2.15) ──────────────────────────────────
class _DiskScanner(threading.Thread):
    """Folder sizes under one drive or folder, like WizTree/TreeSize.

    scandir hands back each file's size and attributes from the directory
    listing itself, so a scan is one listing per folder and no per-file
    calls. Junctions and symlinks are skipped (they would count folders
    twice, or loop); OneDrive files that are online-only are counted
    apart, since they take no space on this disk.
    """
    TOP_FILES = 100
    _REPARSE = 0x400
    _CLOUD = 0x1000 | 0x40000 | 0x400000      # offline | recall-on-open | recall-on-data-access

    def __init__(self, root):
        super().__init__(daemon=True, name='DiskScan')
        self.root = os.path.abspath(root)
        # path -> [own_bytes, total_bytes, own_files, total_files, [child paths]]
        self.nodes = {}
        self.top = []                        # min-heap of (size, path)
        self.files = 0
        self.bytes = 0
        self.cloud = 0
        self.denied = 0
        self.current = self.root
        self.done = False
        self.cancelled = False
        self.secs = 0.0
        self._halt = threading.Event()

    def cancel(self):
        self._halt.set()

    def run(self):
        t0 = time.monotonic()
        try:
            self._scan()
        except Exception as e:
            _note('_DiskScanner.run', e)
        self.secs = time.monotonic() - t0
        self.done = True

    def _scan(self):
        import heapq
        order = []
        nodes = self.nodes
        nodes[self.root] = [0, 0, 0, 0, []]
        stack = [self.root]
        while stack:
            if self._halt.is_set():
                self.cancelled = True
                return
            d = stack.pop()
            node = nodes[d]
            order.append(d)
            self.current = d
            try:
                it = os.scandir(d)
            except OSError:
                self.denied += 1
                continue
            with it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    attrs = getattr(st, 'st_file_attributes', 0)
                    if attrs & self._REPARSE:
                        continue
                    if e.is_dir(follow_symlinks=False):
                        p = e.path
                        nodes[p] = [0, 0, 0, 0, []]
                        node[4].append(p)
                        stack.append(p)
                        continue
                    sz = st.st_size
                    if attrs & self._CLOUD:
                        self.cloud += sz
                        continue
                    node[0] += sz
                    node[2] += 1
                    self.files += 1
                    self.bytes += sz
                    if len(self.top) < self.TOP_FILES:
                        heapq.heappush(self.top, (sz, e.path))
                    elif sz > self.top[0][0]:
                        heapq.heapreplace(self.top, (sz, e.path))
        # a folder is always listed before its subfolders, so walking the
        # order backwards totals every child before its parent
        for d in reversed(order):
            n = nodes[d]
            n[1] = n[0] + sum(nodes[c][1] for c in n[4])
            n[3] = n[2] + sum(nodes[c][3] for c in n[4])

    def largest_files(self, n=50):
        return sorted(self.top, reverse=True)[:n]

class _SlowPoller(threading.Thread):
    """Polls slow hardware reads (~1 s interval) off the main thread.

    nvidia-smi, sensors_battery, disk_io perdisk and cpu_freq can each
    block 10–500 ms.  Caching them here keeps _update_tick() non-blocking.
    CPython's GIL makes single-attribute writes/reads of simple types atomic,
    so no explicit lock is needed for these cached values.
    """
    def __init__(self):
        super().__init__(daemon=True, name='SlowPoller')
        self.cpu_freq_ghz = None   # float | None
        self.battery      = None   # psutil battery namedtuple | None
        self.disk_perdisk = {}     # {disk_name: sdiskio namedtuple}
        self.nvidia_w     = None   # float | None  (GPU watts from nvidia-smi)
        self.nvidia_temp_c = None  # float | None  (GPU °C from nvidia-smi)
        self.lhm_gpu_temp_c = None # float | None  (AMD/Intel GPU °C, no nvidia-smi)
        # The .NET runtime LibreHardwareMonitor needs costs ~35 MB, so it
        # stays unloaded until some UI actually asks to show a GPU
        # temperature (see request_gpu_temp).
        self.lhm_wanted = False
        self.net_kind     = None   # 'wifi' | 'eth' | None (default-route interface)
        self.wifi_signal  = None   # int 0-100 | None (only polled while on Wi-Fi)
        self.wifi         = None   # _Wlan.read() dict | None
        self.wifi_wanted  = False  # the Wi-Fi cell is on the bar
        self._wlan        = None   # opened on first need
        self._netsh_ts    = 0.0
        self.ping_ms      = None   # int | None (round-trip to 1.1.1.1, on demand)
        self.ping_ts      = 0.0    # when ping_ms was measured
        self._stop        = False

    def run(self):
        while not self._stop:
            self._poll()
            time.sleep(1.0)

    def _poll(self):
        try:
            f = psutil.cpu_freq()
            self.cpu_freq_ghz = (f.current / 1000.0) if (f and f.current) else None
        except Exception as _swallowed:
            _note('_SlowPoller._poll', _swallowed)
        try:
            self.battery = psutil.sensors_battery()
        except Exception as _swallowed:
            _note('_SlowPoller._poll', _swallowed)
        try:
            self.disk_perdisk = psutil.disk_io_counters(perdisk=True) or {}
        except Exception as _swallowed:
            _note('_SlowPoller._poll', _swallowed)
        try:
            self.nvidia_w, self.nvidia_temp_c = _nvidia_smi_stats()
        except Exception as _swallowed:
            _note('_SlowPoller._poll', _swallowed)
        # AMD/Intel fallback — only once we're sure there's no NVIDIA GPU to
        # read from nvidia-smi (skips the .NET call entirely on NVIDIA rigs)
        if _NVSMI_OK is False and self.lhm_wanted:
            try:
                self.lhm_gpu_temp_c = _lhm_gpu_temp()
            except Exception as _swallowed:
                _note('_SlowPoller._poll', _swallowed)
        try:
            self.net_kind = _active_net_kind()
        except Exception as _swallowed:
            _note('_SlowPoller._poll', _swallowed)
        # Wi-Fi details: while Wi-Fi carries the traffic, or while the Wi-Fi
        # cell is on the bar (a laptop can be on Wi-Fi *and* a cable)
        if self.net_kind == 'wifi' or self.wifi_wanted:
            try:
                self.wifi = self._read_wifi()
            except Exception as _swallowed:
                _note('_SlowPoller._poll.wifi', _swallowed)
                self.wifi = None
        else:
            self.wifi = None
        self.wifi_signal = self.wifi.get('signal') if self.wifi else None
        # Latency is measured on demand when the Network tooltip opens (see
        # Widget._request_ping) - it used to run here every ~3 s whether or
        # not anyone was looking: 28,800 ping.exe launches and round-trips to
        # 1.1.1.1 a day, for a number shown only while hovering one cell.

    def _read_wifi(self):
        if self._wlan is None:
            self._wlan = _Wlan()
        if self._wlan.ok:
            return self._wlan.read()
        # No WLAN API (service stopped, stripped-down image): the old netsh
        # route, at most every 5 s - it launches a process each time
        if self.net_kind != 'wifi':
            return None
        now = time.monotonic()
        if now - self._netsh_ts < 5 and self.wifi is not None:
            return self.wifi
        self._netsh_ts = now
        sig = _wifi_signal_percent()
        return {'signal': sig} if sig is not None else None

    def request_gpu_temp(self):
        """Arm the AMD/Intel GPU-temperature reader (first caller wins).

        Loading the .NET runtime costs ~35 MB of commit and a couple of
        threads, so it is deliberately not paid at startup: whichever UI
        first wants to display a GPU temperature calls this, and the value
        then refreshes on every poll. A one-shot thread does the initial
        (slow) CLR load so the first reading lands a beat later rather
        than a whole poll interval later.
        """
        if self.lhm_wanted:
            return
        self.lhm_wanted = True
        def _warm():
            try: self.lhm_gpu_temp_c = _lhm_gpu_temp()
            except Exception as _swallowed: _note('_SlowPoller.request_gpu_temp._warm', _swallowed)
        threading.Thread(target=_warm, daemon=True, name='LhmWarmup').start()

    def stop(self):
        self._stop = True

def _entry_focus(widget):
    """Give keyboard focus to an Entry in the Customize window.

    The Customize window is a normal (non-overrideredirect) activatable
    window whose native title bar is stripped via Win32 (see
    CustomizeWindow.open), so it can be the real keyboard-foreground window
    and a plain focus_set() reliably delivers keystrokes to the Entry.
    """
    try:
        widget.focus_set()
    except Exception as _swallowed:
        _note('_entry_focus', _swallowed)
    try:
        ctypes.windll.user32.SetFocus(widget.winfo_id())
    except Exception as _swallowed:
        _note('_entry_focus', _swallowed)

def _safe_wheel(canvas, e):
    """MouseWheel handler for the tab canvases. The bind is global
    (bind_all), so after a tab switch it can still fire for a canvas that was
    destroyed with the old tab — guard instead of raising TclError forever."""
    try:
        if canvas.winfo_exists():
            canvas.yview_scroll(int(-e.delta / 120), 'units')
    except Exception as _swallowed:
        _note('_safe_wheel', _swallowed)

# ── Pill-shaped buttons (v2.15) ────────────────────────────────────────
# Tk has no rounded widgets, so a button becomes a Label/Button showing an
# anti-aliased pill image in its colour, with its text drawn on top
# (compound='center'). Every button-like widget of the settings window is
# converted as it first appears (<Map>), including ones a tab builds later,
# and its config(bg=…/text=…/font=…) keeps working: hover colours and
# relabelling repaint the pill instead of a rectangle.
_PILL_CACHE = {}
_PILL_ROOTS = set()          # path names of windows whose buttons become pills
_PILL_BOUND = [False]

def _pill_photo(master, w, h, fill, back, radius):
    key = (w, h, fill, back, radius)
    img = _PILL_CACHE.get(key)
    if img is None:
        from PIL import Image, ImageDraw, ImageTk
        s = 4                                    # supersample, then shrink: smooth edges
        im = Image.new('RGB', (w * s, h * s), back)
        ImageDraw.Draw(im).rounded_rectangle((0, 0, w * s - 1, h * s - 1),
                                             radius=int(radius * s), fill=fill)
        img = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS), master=master)
        if len(_PILL_CACHE) > 300:
            _PILL_CACHE.clear()                  # widgets keep their own reference
        _PILL_CACHE[key] = img
    return img

def _pillify(w, force=False):
    """Turn a button-like Label/Button into a pill. Button-like = hand cursor,
    text, no image, and a background of its own (or force / _pill_force for
    text buttons that only get a colour on hover)."""
    if getattr(w, '_pill', None) is not None or getattr(w, '_no_pill', False):
        return
    try:
        import tkinter.font as tkfont
        if not w.winfo_exists() or not str(w.cget('text')) or str(w.cget('image')):
            return
        if str(w.cget('cursor')) != 'hand2' and not force:
            return
        back = w.master.cget('bg')
        fill = w.cget('bg')
        if fill == back and not (force or getattr(w, '_pill_force', False)):
            return
        w.winfo_rgb(fill); w.winfo_rgb(back)     # both must be real colours
        st = {'fill': fill, 'W': max(8, w.winfo_reqwidth()), 'H': max(8, w.winfo_reqheight()),
              'text': str(w.cget('text')), 'font': tkfont.Font(root=w, font=w.cget('font'))}
    except Exception:
        return
    real_conf, real_cget = w.configure, w.cget
    is_button = w.winfo_class() == 'Button'

    def _tw(text, font):
        return max(font.measure(line) for line in (text.split('\n') or ['']))

    def paint():
        try:
            bk = w.master.cget('bg')
            img = _pill_photo(w, st['W'], st['H'], st['fill'], bk, min(st['H'] / 2.0, 16))
            w._pill_img = img
            kw = dict(image=img, bg=bk)
            if is_button:
                kw.update(activebackground=bk)
            real_conf(**kw)
        except Exception as _swallowed:
            _note('_pillify.paint', _swallowed)

    def conf(cnf=None, **kw):
        if cnf:
            kw = dict(cnf, **kw)
        if not kw:
            return real_conf()
        repaint = False
        for k in ('bg', 'background'):
            if k in kw:
                st['fill'] = kw.pop(k); repaint = True
        if 'font' in kw:
            try:
                nf = tkfont.Font(root=w, font=kw['font'])
                st['W'] = max(st['H'], st['W'] + _tw(st['text'], nf) - _tw(st['text'], st['font']))
                st['font'] = nf; repaint = True
            except Exception as _swallowed:
                _note('_pillify.conf', _swallowed)
        if 'text' in kw and str(kw['text']) != st['text']:
            nt = str(kw['text'])
            st['W'] = max(st['H'], st['W'] + _tw(nt, st['font']) - _tw(st['text'], st['font']))
            st['text'] = nt; repaint = True
        r = real_conf(**kw) if kw else None
        if repaint:
            paint()
        return r

    def cget(key):
        return st['fill'] if key in ('bg', 'background') else real_cget(key)

    w.configure = w.config = conf
    w.cget = cget
    try:
        opts = dict(compound='center', padx=0, pady=0, bd=0, highlightthickness=0,
                    width=0, height=0, relief='flat')
        if is_button:
            opts.update(activeforeground=real_cget('fg'), overrelief='flat')
        real_conf(**opts)
    except Exception as _swallowed:
        _note('_pillify', _swallowed)
    w._pill = st
    paint()

def _pill_on_map(e):
    w = e.widget
    try:
        p = str(w)
        if any(p.startswith(r + '.') for r in _PILL_ROOTS):
            _pillify(w)
    except Exception as _swallowed:
        _note('_pill_on_map', _swallowed)

def _pill_register(win):
    _PILL_ROOTS.add(str(win))
    if not _PILL_BOUND[0]:
        _PILL_BOUND[0] = True
        for cls in ('Label', 'Button'):
            win.bind_class(cls, '<Map>', _pill_on_map, add='+')


# ── Big colourful icons (v2.16): large emoji, no tiles ─────────────────
# Tk text labels render Segoe UI Emoji as monochrome outlines, so each
# emoji is rasterised to a colour image with Pillow + seguiemj.ttf
# (embedded_color) and cached. GPU gets a drawn graphics card.
_EMOJI_FONT = 'Segoe UI Emoji'
_GPU_CARD_CACHE = {}
_EMOJI_PHOTO_CACHE = {}


# Glyphs that seguiemj renders grey/monochrome (gear, tools, trash,
# monitor, stopwatch, mouse...) are aliased to colourful equivalents or
# to drawn Pillow icons, so no icon anywhere comes out grey/outline.
_ICON_ALIASES = {
    '⚙️': 'GEAR_CARD', '⚙': 'GEAR_CARD',
    '🛠️': '🔨', '🛠': '🔨', '🔧': '🪛',
    '🗑️': 'TRASH_CARD', '🗑': 'TRASH_CARD',
    '🖥️': '📺', '🖥': '📺',
    '⏱️': '⏰', '⏱': '⏰', '⏮️': '⏪',
    '🖱️': 'MOUSE_CARD', '🖱': 'MOUSE_CARD',
    '🛎️': '🔔', '⚠': '⚠️', '★': '⭐',
    # small/unclear/colourless glyphs flagged in the final icon pass:
    # storage box, chequered flag, recycle symbol, crayon, pencil and
    # the grey satellite become drawn colourful icons (rename -> tag)
    '🗃️': 'STORAGE_CARD', '🗃': 'STORAGE_CARD',
    '🏁': 'SPEED_CARD',
    '♻️': 'TRASH_CARD', '♻': 'TRASH_CARD',
    '🖍️': 'DROPPER_CARD', '🖍': 'DROPPER_CARD',
    '✏️': '🏷️', '✏': '🏷️',
    '🛰️': 'DNS_CARD', '🛰': 'DNS_CARD',
}
_DRAWN_CACHE = {}

def _drawn_icon_photo(master, kind, px):
    """Drawn colourful icon (gear / motherboard / trash / mouse),
    supersampled, cached per toplevel. None on failure."""
    try:
        top = master.winfo_toplevel()
    except Exception:
        top = master
    key = (str(top), kind, px)
    if key in _DRAWN_CACHE:
        return _DRAWN_CACHE[key]
    img = None
    try:
        import math as _m
        from PIL import Image, ImageDraw, ImageTk
        s = 4
        W = H = px * s
        im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        u = W / 40.0  # design units: 40x40 box
        def grad(mask, top_col, bot_col):
            body = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            bd = ImageDraw.Draw(body)
            for y in range(H):
                t = y / max(1, H - 1)
                bd.line([(0, y), (W, y)], fill=tuple(
                    round(a + (b - a) * t)
                    for a, b in zip(top_col, bot_col)) + (255,))
            im.paste(body, (0, 0), mask)
        if kind == 'GEAR_CARD':
            cx = cy = 20 * u
            pts = []
            for i in range(8):
                a = i * _m.pi / 4
                for da, r in ((-0.30, 13.5), (-0.16, 18.5),
                              (0.16, 18.5), (0.30, 13.5)):
                    pts.append((cx + r * u * _m.cos(a + da),
                                cy + r * u * _m.sin(a + da)))
            mask = Image.new('L', (W, H), 0)
            ImageDraw.Draw(mask).polygon(pts, fill=255)
            grad(mask, (45, 212, 191), (37, 99, 235))
            d = ImageDraw.Draw(im)
            d.ellipse((cx - 7.5 * u, cy - 7.5 * u, cx + 7.5 * u,
                       cy + 7.5 * u), fill=(11, 15, 24, 255),
                      outline=(224, 242, 254, 255), width=max(1, int(1.6 * u)))
            d.ellipse((cx - 2.6 * u, cy - 2.6 * u, cx + 2.6 * u,
                       cy + 2.6 * u), fill=(250, 204, 21, 255))
        elif kind == 'MOBO_CARD':
            mask = Image.new('L', (W, H), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                (2 * u, 3 * u, 38 * u, 35 * u), radius=3 * u, fill=255)
            grad(mask, (13, 148, 136), (21, 101, 52))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((2 * u, 3 * u, 38 * u, 35 * u),
                                radius=3 * u,
                                outline=(153, 246, 228, 220),
                                width=max(1, int(u)))
            # circuit traces + vias
            for x1, y1, x2, y2 in ((6, 10, 16, 10), (6, 10, 6, 20),
                                   (24, 8, 34, 8), (34, 8, 34, 16),
                                   (8, 28, 18, 28), (28, 24, 28, 31),
                                   (28, 31, 34, 31)):
                d.line([(x1 * u, y1 * u), (x2 * u, y2 * u)],
                       fill=(167, 243, 208, 255), width=max(1, int(1.1 * u)))
            for x, y in ((6, 10), (34, 8), (8, 28), (34, 31), (24, 8)):
                d.ellipse(((x - 1.4) * u, (y - 1.4) * u,
                           (x + 1.4) * u, (y + 1.4) * u),
                          fill=(250, 204, 21, 255))
            # main chip with gold pins
            for i in range(4):
                px_ = (15 + i * 3.4) * u
                d.line([(px_, 11 * u), (px_, 14 * u)],
                       fill=(250, 204, 21, 255), width=max(1, int(u)))
                d.line([(px_, 24 * u), (px_, 27 * u)],
                       fill=(250, 204, 21, 255), width=max(1, int(u)))
            d.rounded_rectangle((13 * u, 14 * u, 27 * u, 24 * u),
                                radius=1.5 * u, fill=(15, 23, 42, 255),
                                outline=(125, 211, 252, 255),
                                width=max(1, int(u)))
            d.ellipse((17.5 * u, 16.5 * u, 22.5 * u, 21.5 * u),
                      fill=(56, 189, 248, 255))
            # capacitors
            for x, y, c in ((8, 16, (244, 114, 182)), (32, 20, (251, 146, 60)),
                            (10, 31, (96, 165, 250))):
                d.ellipse(((x - 2.4) * u, (y - 2.4) * u,
                           (x + 2.4) * u, (y + 2.4) * u), fill=c + (255,),
                          outline=(255, 255, 255, 200), width=max(1, int(0.7 * u)))
            # gold edge contacts
            d.rounded_rectangle((10 * u, 35 * u, 30 * u, 38.5 * u),
                                radius=u, fill=(250, 204, 21, 255))
            for x in range(13, 30, 4):
                d.line([(x * u, 35 * u), (x * u, 38.5 * u)],
                       fill=(146, 64, 14, 255), width=max(1, int(u)))
        elif kind == 'TRASH_CARD':
            mask = Image.new('L', (W, H), 0)
            ImageDraw.Draw(mask).polygon(
                [(9 * u, 13 * u), (31 * u, 13 * u), (28.5 * u, 37 * u),
                 (11.5 * u, 37 * u)], fill=255)
            grad(mask, (248, 113, 113), (185, 28, 28))
            d = ImageDraw.Draw(im)
            for x in (16, 20, 24):
                d.line([(x * u, 17 * u), ((x + (20 - x) * 0.18) * u, 33 * u)],
                       fill=(255, 255, 255, 230), width=max(1, int(1.8 * u)))
            d.rounded_rectangle((6 * u, 9 * u, 34 * u, 13.5 * u),
                                radius=2 * u, fill=(127, 29, 29, 255),
                                outline=(254, 202, 202, 255),
                                width=max(1, int(0.8 * u)))
            d.rounded_rectangle((16 * u, 4.5 * u, 24 * u, 9.5 * u),
                                radius=2 * u, outline=(254, 202, 202, 255),
                                width=max(1, int(2 * u)))
        elif kind == 'MOUSE_CARD':
            mask = Image.new('L', (W, H), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                (11 * u, 3 * u, 29 * u, 37 * u), radius=9 * u, fill=255)
            grad(mask, (167, 139, 250), (79, 70, 229))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((11 * u, 3 * u, 29 * u, 37 * u),
                                radius=9 * u,
                                outline=(221, 214, 254, 220),
                                width=max(1, int(u)))
            d.line([(20 * u, 4 * u), (20 * u, 16 * u)],
                   fill=(221, 214, 254, 255), width=max(1, int(1.2 * u)))
            d.rounded_rectangle((18.2 * u, 8 * u, 21.8 * u, 15 * u),
                                radius=1.8 * u, fill=(250, 204, 21, 255))
        elif kind == 'STORAGE_CARD':
            # stacked database cylinders, blue -> teal -> purple
            for top, col, lite in ((26, (124, 58, 237), (196, 181, 253)),
                                   (17, (13, 148, 136), (94, 234, 212)),
                                   (8, (37, 99, 235), (147, 197, 253))):
                d.rectangle((7 * u, (top + 4) * u, 33 * u, (top + 9) * u),
                            fill=col + (255,))
                d.ellipse((7 * u, top * u, 33 * u, (top + 8) * u),
                          fill=lite + (255,),
                          outline=(255, 255, 255, 220),
                          width=max(1, int(0.8 * u)))
                d.ellipse((7 * u, (top + 5) * u, 33 * u, (top + 13) * u),
                          fill=col + (255,))
                d.arc((7 * u, (top + 5) * u, 33 * u, (top + 13) * u),
                      0, 180, fill=(255, 255, 255, 200),
                      width=max(1, int(0.8 * u)))
            d.ellipse((16.5 * u, 10.2 * u, 23.5 * u, 13.8 * u),
                      fill=(255, 255, 255, 235))
        elif kind == 'SPEED_CARD':
            # speedometer: green/yellow/red arc, needle in the red
            box = (4 * u, 6 * u, 36 * u, 38 * u)
            for a0, a1, col in ((180, 240, (34, 197, 94)),
                                (240, 300, (250, 204, 21)),
                                (300, 360, (239, 68, 68))):
                d.arc(box, a0, a1, fill=col + (255,),
                      width=max(2, int(4.5 * u)))
            for ang in (180, 225, 270, 315, 0):
                r1, r2 = 11.5 * u, 13.5 * u
                cx, cy = 20 * u, 22 * u
                d.line([(cx + r1 * _m.cos(_m.radians(ang)),
                         cy + r1 * _m.sin(_m.radians(ang))),
                        (cx + r2 * _m.cos(_m.radians(ang)),
                         cy + r2 * _m.sin(_m.radians(ang)))],
                       fill=(226, 232, 240, 255),
                       width=max(1, int(1.2 * u)))
            na = _m.radians(-38)
            d.line([(20 * u, 22 * u),
                    (20 * u + 12.5 * u * _m.cos(na),
                     22 * u + 12.5 * u * _m.sin(na))],
                   fill=(248, 113, 113, 255), width=max(2, int(2.4 * u)))
            d.ellipse((16.8 * u, 18.8 * u, 23.2 * u, 25.2 * u),
                      fill=(250, 204, 21, 255),
                      outline=(255, 255, 255, 255),
                      width=max(1, int(0.9 * u)))
            d.rounded_rectangle((11 * u, 31 * u, 29 * u, 36.5 * u),
                                radius=2.5 * u, fill=(30, 41, 59, 255),
                                outline=(125, 211, 252, 255),
                                width=max(1, int(0.9 * u)))
            for i, col in enumerate(((34, 197, 94), (250, 204, 21),
                                     (239, 68, 68))):
                x = (14.5 + i * 5.5) * u
                d.ellipse((x - 1.7 * u, 32.1 * u, x + 1.7 * u, 35.4 * u),
                          fill=col + (255,))
        elif kind == 'DROPPER_CARD':
            # colour picker: pipette with a magenta drop, rainbow dots
            for (x, y), col in zip(((7, 31), (13, 35), (20, 36.5)),
                                   ((239, 68, 68), (250, 204, 21),
                                    (59, 130, 246))):
                d.ellipse(((x - 2.6) * u, (y - 2.6) * u,
                           (x + 2.6) * u, (y + 2.6) * u),
                          fill=col + (255,),
                          outline=(255, 255, 255, 200),
                          width=max(1, int(0.7 * u)))
            # glass tube, diagonal from bottom-left tip to top-right
            d.polygon([(11 * u, 29 * u), (26 * u, 14 * u),
                       (31 * u, 19 * u), (16 * u, 34 * u)],
                      fill=(224, 242, 254, 255),
                      outline=(125, 211, 252, 255))
            d.polygon([(14.5 * u, 27.5 * u), (22 * u, 20 * u),
                       (26 * u, 24 * u), (18.5 * u, 31.5 * u)],
                      fill=(217, 70, 239, 255))
            d.polygon([(9 * u, 31 * u), (12.5 * u, 27.5 * u),
                       (16 * u, 31 * u), (12.5 * u, 34.5 * u)],
                      fill=(100, 116, 139, 255))
            # squeeze bulb
            d.ellipse((25 * u, 3 * u, 38 * u, 16 * u),
                      fill=(244, 114, 182, 255),
                      outline=(253, 224, 71, 255),
                      width=max(1, int(1.2 * u)))
            d.ellipse((28 * u, 5.5 * u, 33 * u, 10.5 * u),
                      fill=(253, 224, 71, 255))
            # falling drop
            d.polygon([(8 * u, 20 * u), (4.5 * u, 27 * u),
                       (11.5 * u, 27 * u)], fill=(217, 70, 239, 255))
            d.ellipse((4.5 * u, 24.5 * u, 11.5 * u, 31.5 * u),
                      fill=(217, 70, 239, 255),
                      outline=(255, 255, 255, 220),
                      width=max(1, int(0.8 * u)))
        elif kind == 'DNS_CARD':
            # blue globe with a yellow lightning bolt (fast DNS)
            mask = Image.new('L', (W, H), 0)
            ImageDraw.Draw(mask).ellipse(
                (3 * u, 3 * u, 33 * u, 33 * u), fill=255)
            grad(mask, (56, 189, 248), (29, 78, 216))
            d = ImageDraw.Draw(im)
            d.ellipse((3 * u, 3 * u, 33 * u, 33 * u),
                      outline=(186, 230, 253, 255),
                      width=max(1, int(1.1 * u)))
            d.ellipse((11 * u, 3 * u, 25 * u, 33 * u),
                      outline=(186, 230, 253, 230),
                      width=max(1, int(1.1 * u)))
            d.line([(3.5 * u, 18 * u), (32.5 * u, 18 * u)],
                   fill=(186, 230, 253, 230), width=max(1, int(1.1 * u)))
            d.arc((3 * u, 8 * u, 33 * u, 24 * u), 15, 165,
                  fill=(186, 230, 253, 200), width=max(1, int(u)))
            d.arc((3 * u, 12 * u, 33 * u, 28 * u), 195, 345,
                  fill=(186, 230, 253, 200), width=max(1, int(u)))
            d.polygon([(27 * u, 18 * u), (20 * u, 30 * u),
                       (25.5 * u, 30 * u), (21 * u, 39 * u),
                       (33 * u, 26 * u), (27.5 * u, 26 * u)],
                      fill=(250, 204, 21, 255),
                      outline=(146, 64, 14, 255))
        else:
            raise ValueError(kind)
        img = ImageTk.PhotoImage(im.resize((px, px), Image.LANCZOS),
                                 master=top)
    except Exception as _swallowed:
        _note('_drawn_icon_photo', _swallowed)
        img = None
    _DRAWN_CACHE[key] = img
    return img

def _emoji_photo(master, icon, px):
    """Colour emoji image (~px square), supersampled, cached per
    toplevel window. None if the colour font/Pillow is unavailable or
    the glyph renders empty — callers fall back to a text label."""
    icon = _ICON_ALIASES.get(icon, icon)
    if icon.endswith('_CARD'):
        return _drawn_icon_photo(master, icon, px)
    try:
        top = master.winfo_toplevel()
    except Exception:
        top = master
    key = (str(top), icon, px)
    if key in _EMOJI_PHOTO_CACHE:
        return _EMOJI_PHOTO_CACHE[key]
    img = None
    try:
        import os as _os
        from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk
        windir = _os.environ.get('WINDIR', r'C:\Windows')
        font_path = _os.path.join(windir, 'Fonts', 'seguiemj.ttf')
        s = 3                                   # supersample factor
        # render at a large base size: some glyphs occupy only a small
        # part of their em box, so we normalize the cropped content to
        # fill the target box below instead of trusting the font size
        base = max(px, 72)
        font = ImageFont.truetype(font_path, base * s)
        pad = 24 * s  # generous canvas: wide/ZWJ glyphs must not clip
        canvas = Image.new('RGBA', (base * s + 2 * pad, base * s + 2 * pad),
                           (0, 0, 0, 0))
        d = ImageDraw.Draw(canvas)
        d.text((pad + base * s // 2, pad + base * s // 2), icon, font=font,
               embedded_color=True, anchor='mm')
        if canvas.getchannel('A').getextrema()[1] == 0:
            raise ValueError('empty glyph')
        # soft drop shadow from the glyph silhouette
        shadow = Image.new('RGBA', canvas.size, (0, 0, 0, 0))
        alpha = canvas.getchannel('A').point(lambda a: a * 3 // 5)
        shadow.paste((0, 0, 0), (0, 2 * s), alpha)
        shadow = shadow.filter(ImageFilter.GaussianBlur(2 * s))
        out = Image.alpha_composite(shadow, canvas)
        # crop to the glyph's real bbox so no wide transparent canvas
        # pushes the label away, then fit centred into an exact px box
        bbox = out.getchannel('A').getbbox()
        if bbox:
            m = 3 * s  # safety margin so edges/shadow never clip
            bbox = (max(0, bbox[0] - m), max(0, bbox[1] - m),
                    min(out.width, bbox[2] + m),
                    min(out.height, bbox[3] + m))
            out = out.crop(bbox)
        # normalize: scale the real content (up OR down) so its larger
        # side fills the box minus a 2px safety margin — every icon ends
        # up the same optical size, none tiny inside its em box
        target = (px - 4) * s
        scale = target / float(max(out.width, out.height))
        out = out.resize((max(1, round(out.width * scale)),
                          max(1, round(out.height * scale))), Image.LANCZOS)
        boxed = Image.new('RGBA', (px * s, px * s), (0, 0, 0, 0))
        boxed.alpha_composite(out, ((px * s - out.width) // 2,
                                    (px * s - out.height) // 2))
        out = boxed.resize((px, px), Image.LANCZOS)
        img = ImageTk.PhotoImage(out, master=top)
    except Exception as _swallowed:
        _note('_emoji_photo', _swallowed)
        img = None
    _EMOJI_PHOTO_CACHE[key] = img
    return img

def _gpu_card_photo(master):
    """Drawn graphics-card icon (purple-blue card, fan, gold PCIe
    contacts), supersampled then shrunk. Cached per master window."""
    key = str(master)
    img = _GPU_CARD_CACHE.get(key)
    if img is not None:
        return img
    try:
        from PIL import Image, ImageDraw, ImageTk
        s = 4
        W, H = 42 * s, 34 * s
        im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        # card body with vertical purple->blue gradient
        body = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(body)
        for y in range(4 * s, 26 * s):
            t = (y - 4 * s) / (22 * s)
            col = (round(168 + (37 - 168) * t), round(85 + (99 - 85) * t),
                   round(247 + (235 - 247) * t), 255)
            bd.line([(2 * s, y), (40 * s, y)], fill=col)
        mask = Image.new('L', (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (2 * s, 4 * s, 40 * s, 26 * s), radius=5 * s, fill=255)
        im.paste(body, (0, 0), mask)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((2 * s, 4 * s, 40 * s, 26 * s), radius=5 * s,
                            outline=(233, 213, 255, 200), width=s)
        # fan: dark hub + three pale blades
        cx, cy, r = 15 * s, 15 * s, 8 * s
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(15, 23, 42, 255))
        import math as _m
        for i in range(3):
            a = i * 2.094 - 1.57
            ex, ey = cx + 5.2 * s * _m.cos(a), cy + 5.2 * s * _m.sin(a)
            d.ellipse((ex - 2.6 * s, ey - 2.6 * s, ex + 2.6 * s, ey + 2.6 * s),
                      fill=(233, 213, 255, 255))
        d.ellipse((cx - 2 * s, cy - 2 * s, cx + 2 * s, cy + 2 * s),
                  fill=(250, 204, 21, 255))
        # accent stripes
        for i, col in enumerate(((250, 204, 21), (125, 211, 252),
                                 (244, 114, 182))):
            y = (9 + i * 5) * s
            d.rounded_rectangle((27 * s, y, 37 * s, y + 3 * s),
                                radius=s, fill=col + (255,))
        # gold PCIe contacts
        d.rounded_rectangle((8 * s, 26 * s, 32 * s, 31 * s), radius=s,
                            fill=(250, 204, 21, 255))
        for x in range(11, 32, 4):
            d.line([(x * s, 26 * s), (x * s, 31 * s)],
                   fill=(146, 64, 14, 255), width=s)
        img = ImageTk.PhotoImage(im.resize((42, 34), Image.LANCZOS),
                                 master=master)
        _GPU_CARD_CACHE[key] = img
        return img
    except Exception as _swallowed:
        _note('_gpu_card_photo', _swallowed)
        return None

def _big_icon(parent, icon, bg, size=20):
    """Large colourful icon label: emoji glyph, or the drawn GPU card
    for the 'GPU_CARD' sentinel. No tile background."""
    if icon == 'GPU_CARD':
        img = _gpu_card_photo(parent)
        if img is not None:
            lbl = tk.Label(parent, image=img, bg=bg, bd=0, anchor='center',
                           width=44, height=38)
            lbl.image = img
            return lbl
        icon = '🎮'
    px = 42 if size >= 24 else 38 if size >= 20 else 36 if size >= 18 \
        else 24 if size >= 12 else 20
    img = _emoji_photo(parent, icon, px)
    if img is not None:
        lbl = tk.Label(parent, image=img, bg=bg, bd=0, anchor='center',
                       width=42 if size >= 18 else px,
                       height=px)
        lbl.image = img
        return lbl
    return tk.Label(parent, text=icon, bg=bg, fg='#ffffff',
                    font=(_EMOJI_FONT, size), width=2, bd=0)

# ── Customize Window (v2.6) ────────────────────────────────────────────
class CustomizeWindow:
    """Custom-chrome settings window with tabbed sections. Live preview."""
    def __init__(self, widget):
        self.w = widget                    # back-ref to Widget
        self.lang = widget.lang
        self.L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
        self.T = CUST_THEME
        self._win = None
        self._tabs = {}
        self._active_tab = 'metrics'
        self._drag_data = None             # for reordering rows
        self._row_widgets = []             # ordered rows in metrics tab
        self._pending = {}                 # staged changes (applied on Apply)
        self._dirty = False
        self._apply_btn = None
        self._status_lbl = None
        self.open()

    # ── window chrome ──
    def open(self):
        if self._win and tk.Toplevel.winfo_exists(self._win):
            self._win.lift(); self._win.focus_force(); return
        win = tk.Toplevel(self.w.root)
        win.title('PulseDeck')
        # Borderless custom-chrome window.  overrideredirect keeps it out of the
        # taskbar/Alt-Tab (so no stray "python.exe" entry) and gives the clean
        # frameless look.  There are no text-input fields in here, so the
        # overrideredirect keyboard-focus limitation doesn't matter.
        win.overrideredirect(True)
        # Briefly mark it topmost so the borderless window surfaces in front on
        # open (an overrideredirect window does not activate itself, so without
        # this it can open hidden behind whatever app currently has focus). We
        # release topmost shortly after (see _drop_topmost) so other windows the
        # user opens afterwards are free to come in front of it.
        win.attributes('-topmost', True)
        self._minimized = False
        win.geometry('760x600')
        win.configure(bg=self.T['bg'])
        try: win.iconbitmap(os.path.join(_base_dir(), 'app.ico'))
        except Exception as _swallowed: _note('CustomizeWindow.open', _swallowed)
        self._win = win
        _pill_register(win)          # its buttons are drawn as pills
        # center on screen
        win.update_idletasks()
        sw = win.winfo_screenwidth(); sh = win.winfo_screenheight()
        ww, wh = 760, 600
        win.geometry(f'{ww}x{wh}+{(sw-ww)//2}+{(sh-wh)//2}')
        self._build_chrome()
        win.bind('<Escape>', lambda e: self.close())
        # ── resize grip (bottom-right) so the window can grow; tabs that use
        #    fill/expand (incl. the responsive Tools grid) adapt automatically ──
        grip = tk.Label(win, text='◢', fg=self.T['muted'], bg=self.T['titlebar'],
                        font=('Segoe UI', 9), cursor='size_nw_se')
        grip.place(relx=1.0, rely=1.0, anchor='se', x=-1, y=-1)
        grip.bind('<ButtonPress-1>', self._rz_press)
        grip.bind('<B1-Motion>', self._rz_drag)
        grip.bind('<ButtonRelease-1>', self._rz_release)
        try:
            self._round_corners(win, 12)
        except Exception as _swallowed:
            _note('CustomizeWindow.open', _swallowed)
        win.lift(); win.focus_force()
        # release always-on-top once it has surfaced, so other windows can be
        # brought in front of the settings window afterwards
        win.after(400, self._drop_topmost)
        # allow restore-from-minimize (see _minimize / _on_restore)
        win.bind('<Map>', self._on_restore)

    def _rz_press(self, e):
        self._rz = (e.x_root, e.y_root,
                    self._win.winfo_width(), self._win.winfo_height())

    def _rz_drag(self, e):
        rz = getattr(self, '_rz', None)
        if not rz:
            return
        x0, y0, w0, h0 = rz
        nw = max(620, w0 + (e.x_root - x0))
        nh = max(460, h0 + (e.y_root - y0))
        self._win.geometry(f'{nw}x{nh}')

    def _rz_release(self, e):
        self._rz = None
        try:
            self._round_corners(self._win, 12)
        except Exception as _swallowed:
            _note('CustomizeWindow._rz_release', _swallowed)

    def _round_corners(self, win, radius):
        # Win32 SetWindowRgn for soft rounded look
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        w = win.winfo_width(); h = win.winfo_height()
        try:
            rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w, h, radius * 2, radius * 2)
            ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
        except Exception as _swallowed:
            _note('CustomizeWindow._round_corners', _swallowed)

    def _build_chrome(self):
        win = self._win; T = self.T
        # ── custom title bar ──
        tb = tk.Frame(win, bg=T['titlebar'], height=42)
        tb.pack(side='top', fill='x'); tb.pack_propagate(False)
        # drag area
        tb.bind('<ButtonPress-1>', self._tb_press)
        tb.bind('<B1-Motion>', self._tb_drag)
        # title
        try:
            emb = tk.PhotoImage(file=os.path.join(_base_dir(), 'icons', 'tray.png'))
            self._tb_emb = emb
            tk.Label(tb, image=emb, bg=T['titlebar']).pack(side='left', padx=(12, 8), pady=6)
        except Exception as _swallowed:
            _note('CustomizeWindow._build_chrome', _swallowed)
        tk.Label(tb, text=self.L['title'], fg=T['text'], bg=T['titlebar'],
                 font=('Segoe UI', 11, 'bold')).pack(side='left')
        # close button
        close_btn = tk.Label(tb, text='✕', fg=T['muted'], bg=T['titlebar'],
                             font=('Segoe UI', 14), padx=18, pady=6, cursor='hand2')
        close_btn.pack(side='right')
        close_btn.bind('<Button-1>', lambda e: self.close())
        close_btn.bind('<Enter>', lambda e: close_btn.config(fg=T['red'], bg='#2a1518'))
        close_btn.bind('<Leave>', lambda e: close_btn.config(fg=T['muted'], bg=T['titlebar']))
        # minimize button (left of close) — sends the window to the taskbar
        min_btn = tk.Label(tb, text='—', fg=T['muted'], bg=T['titlebar'],
                           font=('Segoe UI', 12, 'bold'), padx=16, pady=6,
                           cursor='hand2')
        min_btn.pack(side='right')
        min_btn.bind('<Button-1>', lambda e: self._minimize())
        min_btn.bind('<Enter>', lambda e: min_btn.config(fg=T['text'], bg='#1a2233'))
        min_btn.bind('<Leave>', lambda e: min_btn.config(fg=T['muted'], bg=T['titlebar']))
        # title bar bottom divider
        tk.Frame(win, bg=T['line'], height=1).pack(side='top', fill='x')
        # ── footer FIRST so it reserves bottom space; body fills what's left ──
        self._build_footer(win)
        # ── body: tab bar + content ──
        body = tk.Frame(win, bg=T['bg']); body.pack(side='top', fill='both', expand=True)
        tabs = tk.Frame(body, bg=T['bg2'], width=170)
        tabs.pack(side='left', fill='y'); tabs.pack_propagate(False)
        content = tk.Frame(body, bg=T['bg']); content.pack(side='left', fill='both', expand=True)
        self._content = content
        # tab buttons
        self._tab_buttons = {}
        self._tab_marks = {}
        for tid, key, icon in (
            ('general',    'general',    '⚙️'),
            ('metrics',    'metrics',    '📈'),
            ('appearance', 'appearance', '🎨'),
            ('weather',    'weather_lbl','⛅'),
            ('history',    'history',    '🕘'),
            ('system',     'system',     '🏠'),
            ('tools',      'tools',      '🧰'),
            ('about',      'about',      '💡'),
        ):
            # each entry is a pill drawn on a canvas: filled cyan when open,
            # a soft pill on hover (text stays left-aligned, unlike a Label pill)
            c = tk.Canvas(tabs, height=44, bg=T['bg2'], highlightthickness=0, bd=0,
                          cursor='hand2')
            c.pack(fill='x', padx=10, pady=(1 if tid != 'general' else 8, 1))
            c._label = self.L[key]
            c._tid = tid
            c._state = 'idle'
            c.bind('<Configure>', lambda e, c=c: self._paint_tab(c))
            c.bind('<Button-1>', lambda e, t=tid: self.show_tab(t))
            c.bind('<Enter>', lambda e, c=c, t=tid: (self._paint_tab(c, 'hover')
                                                     if t != self._nav_tab() else None))
            c.bind('<Leave>', lambda e, c=c, t=tid: (self._paint_tab(c, 'idle')
                                                     if t != self._nav_tab() else None))
            self._tab_buttons[tid] = c
        # show initial tab (footer was packed already, above the body)
        self.show_tab(self._active_tab)

    def _build_footer(self, win):
        T = self.T; L = self.L
        # divider
        tk.Frame(win, bg=T['line'], height=1).pack(side='bottom', fill='x')
        foot = tk.Frame(win, bg=T['titlebar'], height=52); foot.pack(side='bottom', fill='x')
        foot.pack_propagate(False)
        # Cancel button (right)
        cancel = tk.Label(foot, text=L['close'], fg=T['muted'], bg=T['titlebar'],
                          font=('Segoe UI', 10), padx=22, pady=10, cursor='hand2')
        cancel._pill_force = True    # no fill of its own, but its hover is a pill
        cancel.pack(side='right', padx=(0, 10))
        cancel.bind('<Button-1>', lambda e: self._on_cancel())
        cancel.bind('<Enter>', lambda e: cancel.config(fg=T['text'], bg='#1a2233'))
        cancel.bind('<Leave>', lambda e: cancel.config(fg=T['muted'], bg=T['titlebar']))
        # Apply button (right of cancel)
        apply_btn = tk.Label(foot, text=L['apply'], fg='#0b0f18', bg=T['line'],
                             font=('Segoe UI', 10, 'bold'),
                             padx=28, pady=10, cursor='hand2')
        apply_btn.pack(side='right', padx=(0, 8))
        apply_btn.bind('<Button-1>', lambda e: self._on_apply())
        self._apply_btn = apply_btn
        # status text on the left (shows when there are pending changes)
        self._status_lbl = tk.Label(foot, text='', fg=T['muted'], bg=T['titlebar'],
                                    font=('Segoe UI', 9), padx=18)
        self._status_lbl.pack(side='left', pady=10)

    def _on_apply(self):
        """Apply changes and KEEP the window open. The bar rebuild happens
        in the next event-loop tick so the click event finishes first."""
        _trace(f'_on_apply ENTER dirty={getattr(self, "_dirty", False)}')
        if not getattr(self, '_dirty', False):
            return
        try: self._win.after(20, self._do_apply_keep_open)
        except Exception: self._do_apply_keep_open()

    def _do_apply_keep_open(self):
        _trace('_do_apply ENTER')
        try:
            # apply language first so subsequent rebuild speaks the new tongue
            if 'language' in self._pending:
                code = self._pending['language']
                self.w.cfg['language'] = code
                self.w.lang = code; self.lang = code
                self.L = CUST_LABELS.get(code, CUST_LABELS['en'])
                del self._pending['language']
            had_lang = 'language' in self._pending
            for k, v in self._pending.items():
                self.w.cfg[k] = v
            _trace(f'  -> merged {list(self._pending.keys())}')
            save_config(self.w.cfg)
            self._pending = {}
            self._dirty = False
            # Rebuild the bar — no in-place repaint of this window, so no
            # half-redrawn state. Apply button just gets a brief "✓ Saved".
            try: self.w._rebuild()
            except Exception as _swallowed: _note('CustomizeWindow._do_apply_keep_open', _swallowed)
            try:
                self._apply_btn.config(text='✓ ' + self.L['apply'],
                                       bg=self.T['green'], fg='#0b0f18')
            except Exception as _swallowed: _note('CustomizeWindow._do_apply_keep_open', _swallowed)
            # Reset the Apply button after a short delay so the user knows
            # subsequent clicks are for new changes.
            try: self._win.after(1200, self._reset_apply_button)
            except Exception as _swallowed: _note('CustomizeWindow._do_apply_keep_open', _swallowed)
        except Exception as e:
            _note('CustomizeWindow._do_apply', e, tb=True)

    def _reset_apply_button(self):
        """After a successful Apply, dim the button back to its idle look."""
        try:
            self._apply_btn.config(text=self.L['apply'],
                                   bg=self.T['line'], fg='#0b0f18')
        except Exception as _swallowed: _note('CustomizeWindow._reset_apply_button', _swallowed)

    def _on_cancel(self):
        """Discard pending changes and close the window."""
        self._pending = {}
        self._dirty = False
        self.close()

    def _tb_press(self, e):
        self._drag_data = (e.x_root - self._win.winfo_x(), e.y_root - self._win.winfo_y())

    def _tb_drag(self, e):
        if not self._drag_data: return
        x = e.x_root - self._drag_data[0]
        y = e.y_root - self._drag_data[1]
        self._win.geometry(f'+{x}+{y}')

    def _drop_topmost(self):
        """Release always-on-top so the user can bring other windows in front."""
        try:
            if self._win: self._win.attributes('-topmost', False)
        except Exception as _swallowed:
            _note('CustomizeWindow._drop_topmost', _swallowed)

    def _minimize(self):
        """Send the borderless window to the taskbar.

        An overrideredirect window can't be iconified and has no taskbar
        button, so we drop overrideredirect first — that gives Windows a real
        taskbar entry and lets iconify() work. _on_restore re-applies the
        custom chrome when the user clicks the taskbar button to restore it."""
        win = self._win
        if not win: return
        try:
            win.update_idletasks()
            self._minimized = True
            win.overrideredirect(False)
            win.iconify()
        except Exception as _swallowed:
            _note('CustomizeWindow._minimize', _swallowed)

    def _on_restore(self, e=None):
        """Re-apply the frameless chrome after a restore-from-minimize."""
        win = self._win
        if not win or not getattr(self, '_minimized', False):
            return
        try:
            if win.state() == 'normal':
                self._minimized = False
                win.overrideredirect(True)
                win.attributes('-topmost', True)
                win.lift(); win.focus_force()
                win.after(300, self._drop_topmost)
                try: self._round_corners(win, 12)
                except Exception as _swallowed: _note('CustomizeWindow._on_restore', _swallowed)
        except Exception as _swallowed:
            _note('CustomizeWindow._on_restore', _swallowed)

    def close(self):
        try: self._win.destroy()
        except Exception as _swallowed: _note('CustomizeWindow.close', _swallowed)
        self._win = None
        try: self.w._customize = None
        except Exception as _swallowed: _note('CustomizeWindow.close', _swallowed)
        # the settings window builds hundreds of widgets + the sysinfo
        # scan; hand those pages back instead of holding them for good
        try: self.w.root.after(500, _trim_working_set)
        except Exception as _swallowed: _note('CustomizeWindow.close', _swallowed)

    # ── tabs ──
    def show_tab(self, tid):
        """ALWAYS deferred: destroying the widget that is currently
        dispatching the click event (e.g. a ▲ button inside the tab we're
        about to clear) freezes Tcl. Deferring by one tick guarantees the
        event handler returns before any widget is destroyed."""
        self._active_tab = tid
        try:
            self._win.after(15, lambda: self._show_tab_now(tid))
        except Exception:
            self._show_tab_now(tid)

    _TOOL_PANELS = ('dns', 'speedtest', 'rename', 'startup', 'diskusage',
                    'battery', 'port', 'hash', 'qr', 'password',
                    'imgconv', 'pomodoro', 'syscheck')

    def _draw_nav_icon(self, c, tid, cx, cy, fg):
        """Big colourful emoji, no tile (approved style)."""
        icons = {
            'general': '⚙️', 'metrics': '📈', 'appearance': '🎨',
            'weather': '⛅', 'history': '🕘', 'system': '🏠',
            'tools': '🧰', 'about': '💡',
        }
        img = _emoji_photo(c, icons.get(tid, '•'), 36)
        if img is not None:
            c._nav_img = img
            c.create_image(cx, cy, image=img)
            return
        c.create_text(cx + 2, cy + 1, text=icons.get(tid, '•'),
                      fill='#000000', font=(_EMOJI_FONT, 20))
        c.create_text(cx, cy, text=icons.get(tid, '•'),
                      fill=fg, font=(_EMOJI_FONT, 20))

    def _paint_tab(self, c, state=None):
        """Draw one sidebar entry: 'active' = cyan pill, 'hover' = soft pill."""
        T = self.T
        if state is not None:
            c._state = state
        try:
            c.delete('all')
            w, h = c.winfo_width(), c.winfo_height()
            if w < 10:
                return
            st = c._state
            if st in ('active', 'hover'):
                fill = T['cyan'] if st == 'active' else '#1f2a3d'
                img = _pill_photo(c, w, h, fill, T['bg2'], h / 2.0)
                c._img = img
                c.create_image(0, 0, image=img, anchor='nw')
            fg = '#0b0f18' if st == 'active' else (T['text'] if st == 'hover' else T['muted'])
            self._draw_nav_icon(c, getattr(c, '_tid', ''), 25, h // 2, fg)
            c.create_text(54, h // 2, text=c._label, anchor='w', fill=fg,
                          font=('Segoe UI', 10, 'bold' if st == 'active' else 'normal'))
        except Exception as _swallowed:
            _note('CustomizeWindow._paint_tab', _swallowed)

    def _nav_tab(self):
        """The sidebar entry for the open tab: tool panels live under Tools."""
        t = getattr(self, '_active_tab', None)
        return 'tools' if t in self._TOOL_PANELS else t

    def _show_tab_now(self, tid):
        if tid != self._active_tab:
            return  # superseded by a newer request
        # update tab button styles; a tool's own panel (DNS Boost, speed
        # test, …) keeps "Tools" lit, so the sidebar still says where you are
        nav = self._nav_tab()
        for k, c in self._tab_buttons.items():
            self._paint_tab(c, 'active' if k == nav else 'idle')
        # clear content (safe now — no event is being dispatched from inside)
        for c in self._content.winfo_children():
            c.destroy()
        # build the selected tab
        getattr(self, f'_tab_{tid}')()

    def _scroll_area(self, pady=4, on_resize=None):
        """A vertically scrollable region filling the content pane.

        Returns (canvas, body): pack the tab's widgets into `body`. The body
        is kept as wide as the canvas viewport so right-packed children stay
        visible; on_resize(event) runs after that for tabs that re-wrap text
        or re-flow a grid. The mouse wheel scrolls this canvas.
        """
        T = self.T
        outer = tk.Frame(self._content, bg=T['bg'])
        outer.pack(fill='both', expand=True, padx=20, pady=pady)
        canvas = tk.Canvas(outer, bg=T['bg'], highlightthickness=0, bd=0)
        sb = tk.Scrollbar(outer, orient='vertical', command=canvas.yview,
                          bg=T['panel'], troughcolor=T['bg2'], activebackground=T['cyan'],
                          bd=0, highlightthickness=0, width=10)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        body = tk.Frame(canvas, bg=T['bg'])
        win = canvas.create_window((0, 0), window=body, anchor='nw')

        def _configure(e):
            try:
                canvas.itemconfig(win, width=e.width)
            except Exception as _swallowed:
                _note('CustomizeWindow._scroll_area', _swallowed)
            if on_resize is not None:
                try:
                    on_resize(e)
                except Exception as _swallowed:
                    _note('CustomizeWindow._scroll_area.on_resize', _swallowed)
        canvas.bind('<Configure>', _configure)
        body.bind('<Configure>',
                  lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind_all('<MouseWheel>', lambda e: _safe_wheel(canvas, e))
        return canvas, body

    def _section(self, title, padx=24):
        T = self.T
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=padx, pady=(14, 6))
        # 'emoji  Title' -> big colourful emoji + title text
        icon, sep, rest = title.partition('  ')
        if sep and rest and len(icon) <= 3:
            _big_icon(f, icon, T['bg'], size=18).pack(side='left', padx=(0, 4))
            title = rest
        tk.Label(f, text=title, fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        tk.Frame(self._content, bg=T['line'], height=1).pack(side='top', fill='x', padx=padx)
        return f

    def _check_row(self, parent, label, cfg_key, on_toggle=None):
        T = self.T
        row = tk.Frame(parent, bg=T['bg']); row.pack(fill='x', padx=24, pady=4)
        var = tk.BooleanVar(value=bool(self.w.cfg.get(cfg_key)))
        cb = tk.Checkbutton(row, text=' ' + label, variable=var, fg=T['text'], bg=T['bg'],
                            selectcolor=T['bg2'], activebackground=T['bg'],
                            activeforeground=T['text'], font=('Segoe UI', 10),
                            bd=0, highlightthickness=0, anchor='w',
                            command=lambda: self._on_check(cfg_key, var.get(), on_toggle))
        cb.pack(side='left', fill='x', expand=True)
        return cb

    def _mark_dirty(self):
        """Flag that there are unsaved/unapplied changes."""
        self._dirty = True
        try:
            if getattr(self, '_apply_btn', None):
                self._apply_btn.config(state='normal',
                                       bg=self.T['cyan'], fg='#0b0f18',
                                       text='● ' + self.L['apply'])
        except Exception as _swallowed:
            _note('CustomizeWindow._mark_dirty', _swallowed)

    def _on_check(self, key, val, on_toggle):
        # write to a staging dict; nothing applies until "Apply" is clicked.
        self._pending[key] = val
        self._mark_dirty()
        if on_toggle:
            # callback that has side-effects we want live (e.g. opening
            # Windows Settings); these are passed-through unchanged.
            try: self._win.after(1, lambda: on_toggle(val))
            except Exception as _swallowed: _note('CustomizeWindow._on_check', _swallowed)

    def _radio_group(self, parent, label, cfg_key, options, on_change=None):
        """options = [(value, label), ...]"""
        T = self.T
        row = tk.Frame(parent, bg=T['bg']); row.pack(fill='x', padx=24, pady=6)
        tk.Label(row, text=label, fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 10), width=20, anchor='w').pack(side='left')
        # Tk's native radiobutton looks blurry on dark themes (no clear
        # selected-state contrast). Custom-drawn pills give clean feedback.
        current = self._pending.get(cfg_key, self.w.cfg.get(cfg_key))
        # collect the rendered pills so we can update them on click
        pills = []
        def render_pills():
            cur = self._pending.get(cfg_key, self.w.cfg.get(cfg_key))
            for val, btn in pills:
                # robust equality across int/float/str
                try:
                    sel = (val == cur) or (str(val) == str(cur)) \
                          or (isinstance(val, (int, float)) and
                              isinstance(cur, (int, float)) and abs(val - cur) < 1e-6)
                except Exception:
                    sel = (val == cur)
                btn.config(text=('● ' if sel else '○ ') + btn._label,
                           fg=(T['cyan'] if sel else T['muted']))
        def make_click(v):
            def _click(e=None):
                self._on_radio(cfg_key, v, on_change)
                render_pills()
            return _click
        for val, lbl in options:
            pill = tk.Label(row, text='○ ' + lbl, fg=T['muted'], bg=T['bg'],
                            font=('Segoe UI', 10), padx=8, pady=2, cursor='hand2')
            pill._label = lbl
            pill.pack(side='left', padx=4)
            pill.bind('<Button-1>', make_click(val))
            pill.bind('<Enter>', lambda e, p=pill:
                      p.config(bg='#1a2233') if 'bg' not in p._label else None)
            pill.bind('<Leave>', lambda e, p=pill: p.config(bg=T['bg']))
            pills.append((val, pill))
        render_pills()

    def _on_radio(self, key, val, on_change):
        self._pending[key] = val
        self._mark_dirty()
        if on_change:
            try: self._win.after(1, lambda: on_change(val))
            except Exception as _swallowed: _note('CustomizeWindow._on_radio', _swallowed)

    # ── General tab ──
    def _tab_general(self):
        T = self.T; L = self.L
        self._section('⚙️  ' + L['general'])
        body = tk.Frame(self._content, bg=T['bg']); body.pack(fill='both', expand=True)
        self._radio_group(body, L['refresh_rate'], 'interval',
                          [(500, '0.5s'), (1000, '1s'), (2000, '2s'), (5000, '5s')],
                          on_change=lambda v: None)
        # language dropdown via radio (compact)
        lr = tk.Frame(body, bg=T['bg']); lr.pack(fill='x', padx=24, pady=6)
        tk.Label(lr, text=L['language'], fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 10), width=20, anchor='w').pack(side='left')
        # Custom dropdown — ttk.Combobox renders poorly on dark themes
        cur_lang = self._pending.get('language', self.w.cfg.get('language') or self.w.lang)
        btn = tk.Label(lr, text=LANG_NAMES.get(cur_lang, 'English') + '  ▾',
                       fg=T['text'], bg=T['panel'], padx=12, pady=4,
                       font=('Segoe UI', 10), cursor='hand2',
                       relief='solid', bd=1, highlightbackground=T['line'])
        btn.pack(side='left')
        def _show_lang_menu(_e=None):
            menu = tk.Toplevel(self._win); menu.overrideredirect(True)
            menu.configure(bg=T['panel'], highlightbackground=T['line'], highlightthickness=1)
            try: menu.attributes('-topmost', True)
            except Exception as _swallowed: _note('CustomizeWindow._tab_general._show_lang_menu', _swallowed)
            x = btn.winfo_rootx(); y = btn.winfo_rooty() + btn.winfo_height() + 2
            menu.geometry(f'+{x}+{y}')
            for code in LANGS:
                row = tk.Label(menu, text=LANG_NAMES[code], fg=T['text'],
                               bg=T['panel'] if code != cur_lang else T['bg2'],
                               padx=18, pady=6, font=('Segoe UI', 10),
                               anchor='w', cursor='hand2', width=18)
                row.pack(fill='x')
                def _pick(c=code, m=menu, b=btn):
                    btn.config(text=LANG_NAMES[c] + '  ▾')
                    try: m.destroy()
                    except Exception as _swallowed: _note('CustomizeWindow._tab_general._show_lang_menu._pick', _swallowed)
                    self._on_lang_change(c)
                row.bind('<Button-1>', lambda e, p=_pick: p())
                row.bind('<Enter>', lambda e, r=row: r.config(bg=T['bg2']))
                row.bind('<Leave>', lambda e, r=row, c=code:
                         r.config(bg=T['panel'] if c != cur_lang else T['bg2']))
            # Close on click-outside / Escape via a modal grab. FocusOut is
            # unreliable here: the parent window is overrideredirect and never
            # holds keyboard focus, which made the menu close instantly.
            def _close(_e=None, m=menu):
                try: m.grab_release()
                except Exception as _swallowed: _note('CustomizeWindow._tab_general._show_lang_menu._close', _swallowed)
                try: m.destroy()
                except Exception as _swallowed: _note('CustomizeWindow._tab_general._show_lang_menu._close', _swallowed)
            def _outside(e, m=menu):
                try:
                    if not m.winfo_exists():
                        return
                    inside = (m.winfo_rootx() <= e.x_root <= m.winfo_rootx() + m.winfo_width()
                              and m.winfo_rooty() <= e.y_root <= m.winfo_rooty() + m.winfo_height())
                    if not inside:
                        _close()
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_general._show_lang_menu._outside', _swallowed)
            menu.bind('<Button-1>', _outside, add='+')
            menu.bind('<Escape>', _close)
            menu.update_idletasks()
            try: menu.grab_set()
            except Exception as _swallowed: _note('CustomizeWindow._tab_general._show_lang_menu', _swallowed)
        btn.bind('<Button-1>', _show_lang_menu)
        btn.bind('<Enter>', lambda e: btn.config(bg=T['bg2']))
        btn.bind('<Leave>', lambda e: btn.config(bg=T['panel']))
        self._check_row(body, L['lock_pos'], 'locked')
        self._check_row(body, L['tooltips'], 'tooltips')
        self._check_row(body, L.get('hide_fs', 'Hide when an app goes fullscreen'),
                        'follow_taskbar')
        self._check_row(body, '🔔  ' + L.get('perf_alerts', 'Performance alerts (CPU/RAM/battery)'),
                        'perf_alerts_on')
        self._check_row(body, '⌨  ' + L.get('hk_lbl', 'Global hotkeys'), 'hotkeys_on')
        # show each chord and whether it actually registered — another app
        # (PowerToys itself, most likely) may already own it
        hk = getattr(self.w, '_hotkeys', None)
        for _name, _key in (('colorpicker', 't_colorpicker'), ('alwaysontop', 't_alwaysontop')):
            chord = HOTKEYS[_name][2]
            taken = hk is not None and hk.active.get(_name) is False
            txt = '        ' + chord + '  ·  ' + L.get(_key, _name)
            if taken:
                txt += '   (' + L.get('hk_taken', 'in use by another app') + ')'
            tk.Label(body, text=txt, fg=(T['orange'] if taken else T['muted']),
                     bg=T['bg'], font=('Segoe UI', 8)).pack(anchor='w', padx=24)
        tk.Label(body, text='        ' + L.get('hk_hint', ''), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 8), wraplength=500,
                 justify='left').pack(anchor='w', padx=24, pady=(0, 4))
        self._check_row(body, L['check_upd'], 'check_updates')
        # startup row: a button that opens Settings (MSIX) or toggles (Win32)
        srow = tk.Frame(body, bg=T['bg']); srow.pack(fill='x', padx=24, pady=10)
        if _is_msix():
            b = tk.Button(srow, text='🚀  ' + L['startup'] + '  →  Windows Settings',
                          command=lambda: _open_startup_settings(),
                          bg=T['panel'], fg=T['text'], bd=0,
                          font=('Segoe UI', 10), padx=16, pady=8,
                          activebackground=T['bg2'], activeforeground=T['cyan'],
                          cursor='hand2')
            b.pack(side='left')
        else:
            var = tk.BooleanVar(value=is_startup_enabled())
            cb = tk.Checkbutton(srow, text='  🚀  ' + L['startup'], variable=var,
                                fg=T['text'], bg=T['bg'], selectcolor=T['bg2'],
                                activebackground=T['bg'], activeforeground=T['text'],
                                font=('Segoe UI', 10), bd=0,
                                command=lambda: set_startup(var.get()))
            cb.pack(side='left')
        # reset position
        rp = tk.Button(self._content, text='⤺  ' + L['reset_pos'],
                       command=lambda: (self.w._act_reposition(),),
                       bg=T['panel'], fg=T['text'], bd=0,
                       font=('Segoe UI', 10), padx=14, pady=6,
                       activebackground=T['bg2'], activeforeground=T['cyan'],
                       cursor='hand2')
        rp.pack(side='top', anchor='w', padx=24, pady=10)

    def _on_lang_change(self, code):
        # Stage only — language switch happens on Apply.
        self._pending['language'] = code
        self._mark_dirty()

    # ── Metrics tab (with drag-reorder) ──
    def _tab_metrics(self):
        T = self.T; L = self.L
        self._section('📈  ' + L['show_hide'])
        # Scrollable: eight metric rows plus the per-drive picker overflow a
        # 600-px window. Drag-to-reorder still works inside the canvas because
        # _row_drag compares absolute screen coords (winfo_rooty vs e.y_root),
        # which scrolling keeps consistent on both sides.
        mcanvas, holder = self._scroll_area(pady=(4, 0))

        hint = tk.Label(holder, text='  ' + L['drag_hint'], fg=T['muted'],
                        bg=T['bg'], font=('Segoe UI', 9))
        hint.pack(anchor='w', padx=4)
        wrap = tk.Frame(holder, bg=T['bg'])
        wrap.pack(fill='both', expand=True, pady=8)
        self._row_widgets = []
        order = self._get_order()
        for cid in order:
            self._build_metric_row(wrap, cid)
        # Per-drive space cells. Their only picker used to be a tray submenu
        # that is no longer shown, which left a feature the README and the
        # Store listing both advertise with no UI at all — this restores it.
        drives = list_drives()
        if drives:
            tk.Frame(holder, bg=T['line'], height=1).pack(
                fill='x', padx=4, pady=(8, 6))
            tk.Label(holder, text=L.get('drive_space', 'Free space per drive'),
                     fg=T['text'], bg=T['bg'], font=('Segoe UI', 10, 'bold')).pack(
                         anchor='w', padx=4)
            tk.Label(holder, text=L.get('drive_space_hint', ''),
                     fg=T['muted'], bg=T['bg'], font=('Segoe UI', 8),
                     wraplength=500, justify='left').pack(anchor='w', padx=4)
            drow = tk.Frame(holder, bg=T['bg'])
            drow.pack(fill='x', padx=4, pady=(4, 0))

            def _toggle_drive(letter, var):
                ds = [d for d in self.w.cfg.get('disks', []) if d != letter]
                if var.get():
                    ds.append(letter)
                self.w.cfg['disks'] = sorted(ds)
                save_config(self.w.cfg)
                self.w._rebuild()

            for letter in drives:
                v = tk.BooleanVar(value=letter in (self.w.cfg.get('disks') or []))
                tk.Checkbutton(drow, text=' ' + letter, variable=v,
                               fg=T['text'], bg=T['bg'], selectcolor=T['bg2'],
                               activebackground=T['bg'], activeforeground=T['text'],
                               font=('Segoe UI', 9), bd=0, highlightthickness=0,
                               command=lambda l=letter, var=v: _toggle_drive(l, var)
                               ).pack(side='left', padx=(0, 14))

        # reset button bottom
        rb = tk.Button(holder, text='⤺  ' + L['reset'],
                       command=self._reset_order,
                       bg=T['panel'], fg=T['text'], bd=0,
                       font=('Segoe UI', 10), padx=14, pady=6,
                       activebackground=T['bg2'], activeforeground=T['cyan'],
                       cursor='hand2')
        rb.pack(side='top', anchor='w', padx=4, pady=10)

    def _build_metric_row(self, parent, cid):
        T = self.T
        meta = next((m for m in CELL_META if m[0] == cid), None)
        if not meta: return
        _, name, icon, cfg_key = meta
        # NO highlightthickness — the 1-px dark "border" the user reported
        # was Tk's default highlight rectangle around each row frame
        row = tk.Frame(parent, bg=T['panel'], height=44, bd=0, highlightthickness=0)
        row.pack(fill='x', pady=1); row.pack_propagate(False)
        # ☰ drag handle — drag the row up/down to reorder.
        # (The old freeze was never the drag itself: the bar's _bind_events
        #  was hijacking clicks inside this window. That's fixed, so the
        #  natural drag UX is back.)
        handle = tk.Label(row, text='☰', fg=T['muted'], bg=T['panel'],
                          font=('Segoe UI', 12), padx=12, cursor='hand2')
        handle.pack(side='left')
        handle.bind('<Enter>', lambda e, w=handle: w.config(fg=T['cyan']))
        handle.bind('<Leave>', lambda e, w=handle: w.config(fg=T['muted']))
        for w_ in (handle, row):
            w_.bind('<ButtonPress-1>', lambda e, r=row: self._row_press(e, r))
            w_.bind('<B1-Motion>', lambda e, r=row: self._row_drag(e, r))
            w_.bind('<ButtonRelease-1>', lambda e, r=row: self._row_release(e, r))
        # checkbox (custom-drawn for the dark theme)
        is_on = bool(self._pending.get(cfg_key, self.w.cfg.get(cfg_key)))
        chk = tk.Label(row, text=('☑' if is_on else '☐'),
                       fg=T['green'] if is_on else T['muted'],
                       bg=T['panel'], font=('Segoe UI', 14, 'bold'),
                       padx=10, cursor='hand2')
        chk.pack(side='left')
        def _toggle(e=None, k=cfg_key, lbl=chk):
            new = not bool(self._pending.get(k, self.w.cfg.get(k)))
            lbl.config(text='☑' if new else '☐',
                       fg=T['green'] if new else T['muted'])
            self._on_check(k, new, None)
        chk.bind('<Button-1>', _toggle)
        # big colourful icon + name
        name = self.L.get('cell_' + cid, name)
        _big_icon(row, icon, T['panel'], size=20).pack(side='left', padx=(2, 4))
        tk.Label(row, text=name, fg=T['text'], bg=T['panel'],
                 font=('Segoe UI', 11)).pack(side='left', padx=4)
        row._cell_id = cid
        self._row_widgets.append(row)

    def _move_row(self, cid, direction):
        """Move a row up (direction=-1) or down (direction=+1) in the order."""
        order = self._get_order()
        try:
            i = order.index(cid)
        except ValueError:
            return
        j = i + direction
        if j < 0 or j >= len(order):
            return
        order[i], order[j] = order[j], order[i]
        self._pending['cell_order'] = order
        self._mark_dirty()
        # repaint the metrics tab to show the new order
        try: self.show_tab('metrics')
        except Exception as _swallowed: _note('CustomizeWindow._move_row', _swallowed)

    def _get_order(self):
        # staged order takes precedence over the saved one
        staged = self._pending.get('cell_order', 'unset')
        if staged != 'unset':
            order = staged or DEFAULT_CELL_ORDER
        else:
            order = self.w.cfg.get('cell_order') or DEFAULT_CELL_ORDER
        ids = set(c[0] for c in CELL_META)
        order = [c for c in order if c in ids]
        for c in DEFAULT_CELL_ORDER:
            if c not in order: order.append(c)
        return order

    # ── ghost-target drag: nothing moves DURING the drag (no repacking,
    #    no stale geometry, no oscillation). We only highlight the row the
    #    cursor is over; the single reorder happens at release. ──
    def _row_press(self, e, row):
        self._drag_row = row
        self._drag_target = None
        row.config(bg=self.T['bg2'])
        for c in row.winfo_children():
            try: c.config(bg=self.T['bg2'])
            except Exception as _swallowed: _note('CustomizeWindow._row_press', _swallowed)

    def _row_drag(self, e, row):
        if getattr(self, '_drag_row', None) != row: return
        # geometry is STABLE during the whole drag (nothing is repacked),
        # so winfo_rooty values are always correct here
        target = None
        for r in self._row_widgets:
            if r is row: continue
            try:
                y1 = r.winfo_rooty()
                if y1 <= e.y_root <= y1 + r.winfo_height():
                    target = r
                    break
            except Exception as _swallowed:
                _note('CustomizeWindow._row_drag', _swallowed)
                continue
        old = getattr(self, '_drag_target', None)
        if target is old: return
        # clear previous target highlight
        if old is not None:
            try:
                old.config(bg=self.T['panel'])
                for c in old.winfo_children():
                    try: c.config(bg=self.T['panel'])
                    except Exception as _swallowed: _note('CustomizeWindow._row_drag', _swallowed)
            except Exception as _swallowed: _note('CustomizeWindow._row_drag', _swallowed)
        # highlight the new target
        if target is not None:
            try:
                target.config(bg='#1d3a52')
                for c in target.winfo_children():
                    try: c.config(bg='#1d3a52')
                    except Exception as _swallowed: _note('CustomizeWindow._row_drag', _swallowed)
            except Exception as _swallowed: _note('CustomizeWindow._row_drag', _swallowed)
        self._drag_target = target

    def _row_release(self, e, row):
        if getattr(self, '_drag_row', None) is None:
            return
        src = self._drag_row
        tgt = getattr(self, '_drag_target', None)
        self._drag_row = None
        self._drag_target = None
        # restore colours on both rows
        for r in (src, tgt):
            if r is None: continue
            try:
                r.config(bg=self.T['panel'])
                for c in r.winfo_children():
                    try: c.config(bg=self.T['panel'])
                    except Exception as _swallowed: _note('CustomizeWindow._row_release', _swallowed)
            except Exception as _swallowed: _note('CustomizeWindow._row_release', _swallowed)
        if tgt is None or tgt is src:
            return   # plain click / dropped on itself — nothing to do
        # single reorder: move src to tgt's position
        try:
            rows = self._row_widgets
            i, j = rows.index(src), rows.index(tgt)
            rows.insert(j, rows.pop(i))
            for rr in rows:
                rr.pack_forget()
            for rr in rows:
                rr.pack(fill='x', pady=3)
            self._pending['cell_order'] = [r._cell_id for r in rows]
            self._mark_dirty()
        except Exception as _swallowed:
            _note('CustomizeWindow._row_release', _swallowed)

    def _reset_order(self):
        self._pending['cell_order'] = None
        self._mark_dirty()
        # rebuild the metrics tab to show the default order visually
        self.show_tab('metrics')

    # ── Appearance tab ──
    def _tab_appearance(self):
        T = self.T; L = self.L
        self._section('🎨  ' + L['appearance'])
        body = tk.Frame(self._content, bg=T['bg']); body.pack(fill='both', expand=True)
        # theme dropdown
        tr = tk.Frame(body, bg=T['bg']); tr.pack(fill='x', padx=24, pady=8)
        tk.Label(tr, text=L['theme'], fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 10), width=20, anchor='w').pack(side='left')
        # custom theme dropdown
        cur_theme = self._pending.get('theme', self.w.cfg.get('theme', 'default'))
        tname = lambda n: L.get('theme_' + n, n.capitalize())
        tbtn = tk.Label(tr, text=tname(cur_theme) + '  ▾',
                        fg=T['text'], bg=T['panel'], padx=12, pady=4,
                        font=('Segoe UI', 10), cursor='hand2',
                        relief='solid', bd=1, highlightbackground=T['line'])
        tbtn.pack(side='left')
        def _show_theme_menu(_e=None):
            menu = tk.Toplevel(self._win); menu.overrideredirect(True)
            menu.configure(bg=T['panel'], highlightbackground=T['line'], highlightthickness=1)
            try: menu.attributes('-topmost', True)
            except Exception as _swallowed: _note('CustomizeWindow._tab_appearance._show_theme_menu', _swallowed)
            x = tbtn.winfo_rootx(); y = tbtn.winfo_rooty() + tbtn.winfo_height() + 2
            menu.geometry(f'+{x}+{y}')
            for name in THEMES:
                row = tk.Label(menu, text=tname(name), fg=T['text'],
                               bg=T['panel'] if name != cur_theme else T['bg2'],
                               padx=18, pady=6, font=('Segoe UI', 10),
                               anchor='w', cursor='hand2', width=18)
                row.pack(fill='x')
                def _pick(n=name, m=menu, b=tbtn):
                    b.config(text=tname(n) + '  ▾')
                    try: m.destroy()
                    except Exception as _swallowed: _note('CustomizeWindow._tab_appearance._show_theme_menu._pick', _swallowed)
                    self._on_radio('theme', n, None)
                row.bind('<Button-1>', lambda e, p=_pick: p())
                row.bind('<Enter>', lambda e, r=row: r.config(bg=T['bg2']))
                row.bind('<Leave>', lambda e, r=row, n=name:
                         r.config(bg=T['panel'] if n != cur_theme else T['bg2']))
            # Close on click-outside / Escape via a modal grab (see lang menu).
            def _close(_e=None, m=menu):
                try: m.grab_release()
                except Exception as _swallowed: _note('CustomizeWindow._tab_appearance._show_theme_menu._close', _swallowed)
                try: m.destroy()
                except Exception as _swallowed: _note('CustomizeWindow._tab_appearance._show_theme_menu._close', _swallowed)
            def _outside(e, m=menu):
                try:
                    if not m.winfo_exists():
                        return
                    inside = (m.winfo_rootx() <= e.x_root <= m.winfo_rootx() + m.winfo_width()
                              and m.winfo_rooty() <= e.y_root <= m.winfo_rooty() + m.winfo_height())
                    if not inside:
                        _close()
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_appearance._show_theme_menu._outside', _swallowed)
            menu.bind('<Button-1>', _outside, add='+')
            menu.bind('<Escape>', _close)
            menu.update_idletasks()
            try: menu.grab_set()
            except Exception as _swallowed: _note('CustomizeWindow._tab_appearance._show_theme_menu', _swallowed)
        tbtn.bind('<Button-1>', _show_theme_menu)
        tbtn.bind('<Enter>', lambda e: tbtn.config(bg=T['bg2']))
        tbtn.bind('<Leave>', lambda e: tbtn.config(bg=T['panel']))
        t = self.w.t
        self._radio_group(body, L['size'], 'font_scale',
                          [('small', t('small')), ('normal', t('normal')),
                           ('large', t('large'))])
        self._radio_group(body, L['orientation'], 'orientation',
                          [('horizontal', '⇔'), ('vertical', '⇕')])
        self._radio_group(body, L.get('bar_marker', 'Bar marker'), 'bar_labels',
                          [('icon', L.get('marker_icon', 'Icons')),
                           ('text', L.get('marker_text', 'Text'))])
        self._radio_group(body, L.get('ap_bar_style', 'Bar style'), 'bar_style',
                          [('glass', L.get('style_glass', 'Glass pill')),
                           ('classic', L.get('style_classic', 'Classic'))])
        self._check_row(body, L['stacked'], 'stacked')
        # When two-row mode is OFF, which of the two rows survives?
        self._radio_group(body, '└ ' + L['single_row'], 'single_row_mode',
                          [('percent', L['row_percent']),
                           ('detail', L['row_detail'])])
        self._check_row(body, L['sparklines'], 'sparklines')
        self._check_row(body, L['on_taskbar'], 'on_taskbar')
        self._check_row(body, L.get('ap_transparent', 'Transparent background'), 'transparent_bg')
        # opacity
        self._radio_group(body, L.get('ap_opacity', 'Background opacity'),
                          'opacity', [(0.5, '50%'), (0.7, '70%'),
                                      (0.85, '85%'), (1.0, '100%')])
        # network unit
        self._radio_group(body, L.get('ap_netunit', 'Network speed in'), 'net_unit',
                          [('bytes', 'MB/s'), ('bits', 'Mbps')])

    def _weather_settings(self, body):
        """Weather unit + location (a city, or auto-locate by IP)."""
        T = self.T; L = self.L
        self._radio_group(body, L.get('wx_unit', 'Temperature unit'), 'weather_unit',
                          [('C', '°C'), ('F', '°F'), ('K', 'K')],
                          on_change=lambda v: setattr(self.w, '_weather_dirty', True))
        # location row: current city (or "auto by IP") + a button to change it
        row = tk.Frame(body, bg=T['bg']); row.pack(fill='x', padx=24, pady=(10, 2))
        tk.Label(row, text=L.get('weather_city', 'City'), fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 10), width=20, anchor='w').pack(side='left')
        def _display():
            c = self.w.cfg.get('weather_city', '')
            return c if c else ('📍 ' + L.get('weather_auto', 'Auto (by IP)'))
        city_lbl = tk.Label(row, text=_display(), fg=T['text'], bg=T['bg'],
                            font=('Segoe UI', 10))
        city_lbl.pack(side='left', padx=(0, 10))
        change = tk.Label(row, text='✏  ' + self.w.t('setcity'), fg=T['cyan'], bg=T['panel'],
                          font=('Segoe UI', 9), padx=10, pady=4, cursor='hand2')
        change.pack(side='left')
        def _on_change(_e=None):
            result = self.w._act_set_city(parent=self._win, title=L.get('weather_city', 'City'))
            if result is not None:
                city_lbl.config(text=_display())
        change.bind('<Button-1>', _on_change)
        tk.Label(body, text='   ' + L.get('weather_city_hint', ''), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 8)).pack(anchor='w', padx=24, pady=(2, 0))
        # shortcut to the Windows privacy page where Location is switched on —
        # auto-locate prefers the system fix, which needs that toggle enabled
        loc_btn = tk.Label(body, text='📍  ' + L.get('weather_loc_btn',
                           'Windows location settings'),
                           fg=T['cyan'], bg=T['panel'], font=('Segoe UI', 9),
                           padx=12, pady=5, cursor='hand2')
        loc_btn.pack(anchor='w', padx=24, pady=(8, 0))
        def _open_loc(_e=None):
            try: os.startfile('ms-settings:privacy-location')
            except Exception as _swallowed: _note('CustomizeWindow._weather_settings._open_loc', _swallowed)
        loc_btn.bind('<Button-1>', _open_loc)
        loc_btn.bind('<Enter>', lambda e: loc_btn.config(bg=T['bg2']))
        loc_btn.bind('<Leave>', lambda e: loc_btn.config(bg=T['panel']))

    # ── Bulk rename tab (v2.13) ──
    def _tab_rename(self):
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, '✏️', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L.get('rn_title', 'Bulk rename'), fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        tk.Label(self._content, text='   ' + L.get('desc__t_rename', ''), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 9), wraplength=520, justify='left').pack(
                     side='top', anchor='w', padx=24)
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))

        state = {'folder': self.w.cfg.get('rename_folder') or '', 'files': []}

        # ── folder row ──
        fr = tk.Frame(self._content, bg=T['bg'])
        fr.pack(side='top', fill='x', padx=24, pady=(10, 2))
        tk.Label(fr, text=L.get('rn_folder', 'Folder'), fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 9), width=14, anchor='w').pack(side='left')
        path_lbl = tk.Label(fr, text='—', fg=T['text'], bg=T['bg'], font=('Segoe UI', 9),
                            anchor='w')
        path_lbl.pack(side='left', fill='x', expand=True)
        pick = tk.Label(fr, text='📂  ' + L.get('rn_choose', 'Choose folder…'), fg=T['cyan'],
                        bg=T['bg2'], font=('Segoe UI', 9), padx=10, pady=4, cursor='hand2')
        pick.pack(side='right')

        # ── find / replace ──
        def field(label):
            # A StringVar trace, not <KeyRelease>: the preview then also updates
            # on a right-click paste or any programmatic change, not just typing.
            row = tk.Frame(self._content, bg=T['bg'])
            row.pack(side='top', fill='x', padx=24, pady=2)
            # width 18: "Αντικατάσταση με" / "Remplacer par" ran into the field at 14
            tk.Label(row, text=label, fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9),
                     width=18, anchor='w').pack(side='left')
            var = tk.StringVar()
            e = tk.Entry(row, textvariable=var, bg=T['bg2'], fg=T['text'],
                         insertbackground=T['text'], relief='flat', font=('Consolas', 10))
            e.pack(side='left', fill='x', expand=True, ipady=4)
            var.trace_add('write', lambda *_a: refresh())
            return var
        v_find = field(L.get('rn_find', 'Find'))
        v_repl = field(L.get('rn_replace', 'Replace with'))

        opts = tk.Frame(self._content, bg=T['bg'])
        opts.pack(side='top', fill='x', padx=24, pady=(6, 2))
        v_regex = tk.BooleanVar(value=False)
        v_case  = tk.BooleanVar(value=False)
        v_ext   = tk.BooleanVar(value=False)
        boxes = []
        for var, text in ((v_regex, L.get('rn_regex', 'Regular expression')),
                          (v_case,  L.get('rn_case', 'Match case')),
                          (v_ext,   L.get('rn_ext', 'Include file extension'))):
            boxes.append(tk.Checkbutton(opts, text=' ' + text, variable=var, fg=T['text'],
                                        bg=T['bg'], selectcolor=T['bg2'], activebackground=T['bg'],
                                        activeforeground=T['text'], font=('Segoe UI', 9),
                                        bd=0, highlightthickness=0,
                                        command=lambda: refresh()))

        def _flow(_e=None):
            # one row when they all fit, otherwise one per line: in Greek
            # the third box ran past the window edge
            avail = opts.winfo_width()
            one_row = sum(b.winfo_reqwidth() + 16 for b in boxes) <= avail or avail <= 1
            for i, b in enumerate(boxes):
                b.grid(row=0 if one_row else i, column=i if one_row else 0,
                       sticky='w', padx=(0, 16))
        opts.bind('<Configure>', _flow)
        _flow()

        # ── summary + apply ──
        ar = tk.Frame(self._content, bg=T['bg'])
        ar.pack(side='top', fill='x', padx=24, pady=(8, 4))
        count_lbl = tk.Label(ar, text='', fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9))
        count_lbl.pack(side='left')
        apply_btn = tk.Label(ar, text='✏  ' + L.get('rn_apply', 'Rename'), fg=T['muted'],
                             bg=T['bg2'], font=('Segoe UI', 9, 'bold'),
                             padx=14, pady=5)
        apply_btn.pack(side='right')

        # ── preview list ──
        canvas, body = self._scroll_area()

        def load_files():
            folder = state['folder']
            state['files'] = []
            if folder and os.path.isdir(folder):
                try:
                    state['files'] = sorted(
                        n for n in os.listdir(folder)
                        if os.path.isfile(os.path.join(folder, n)))
                except OSError:
                    state['files'] = []
            path_lbl.config(text=folder or '—')

        def refresh(_e=None):
            for ch in body.winfo_children():
                ch.destroy()
            files = state['files']
            if not files:
                tk.Label(body, text=L.get('rn_nofiles', 'No files in this folder.'),
                         fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9)).pack(
                             anchor='w', padx=6, pady=6)
                count_lbl.config(text='')
                set_apply(0)
                return
            plan = plan_rename(files, v_find.get(), v_repl.get(),
                               use_regex=v_regex.get(), match_case=v_case.get(),
                               include_ext=v_ext.get())
            changed = 0
            for old, new, problem in plan:
                if problem is None and new != old:
                    changed += 1
                row = tk.Frame(body, bg=T['panel'] if problem else T['bg'])
                row.pack(fill='x', pady=1)
                tk.Label(row, text=old, fg=T['muted'], bg=row['bg'], font=('Consolas', 9),
                         anchor='w', width=34).pack(side='left', padx=(6, 0))
                if problem:
                    note = L.get('rn_invalid' if problem == 'invalid' else 'rn_dup', problem)
                    tk.Label(row, text='⚠  ' + note, fg=T['orange'], bg=row['bg'],
                             font=('Segoe UI', 9), anchor='w').pack(side='left', padx=8)
                elif new == old:
                    tk.Label(row, text='=', fg=T['line'], bg=row['bg'],
                             font=('Segoe UI', 9)).pack(side='left', padx=8)
                else:
                    tk.Label(row, text='→', fg=T['cyan'], bg=row['bg'],
                             font=('Segoe UI', 9)).pack(side='left', padx=6)
                    tk.Label(row, text=new, fg=T['green'], bg=row['bg'],
                             font=('Consolas', 9), anchor='w').pack(side='left')
            count_lbl.config(
                text=(L.get('rn_changed', '{n} of {t} will change')
                      .replace('{n}', str(changed)).replace('{t}', str(len(files))))
                if v_find.get() else L.get('rn_nothing', ''))
            state['plan'] = plan
            set_apply(changed)

        def set_apply(n):
            if n > 0:
                apply_btn.config(fg=T['cyan'], bg=T['panel'], cursor='hand2')
            else:
                apply_btn.config(fg=T['line'], bg=T['bg2'], cursor='')

        def do_apply(_e=None):
            plan = state.get('plan') or []
            n = sum(1 for o, nw, p in plan if p is None and nw != o)
            if not n:
                return
            msg = L.get('rn_confirm', 'Rename {n} file(s)?').replace('{n}', str(n))
            self._confirm(msg, lambda: run_apply(plan), danger=True)

        def run_apply(plan):
            done, errors = apply_rename(state['folder'], plan)
            load_files()
            refresh()
            if errors:
                self.w._toast('⚠  ' + errors[0][:80])
            else:
                self._tool_toast(L.get('rn_done', '{n} file(s) renamed')
                                 .replace('{n}', str(done)))

        def choose(_e=None):
            try:
                from tkinter import filedialog
                d = filedialog.askdirectory(parent=self._win,
                                            initialdir=state['folder'] or None)
            except Exception:
                d = None
            if d:
                state['folder'] = os.path.normpath(d)
                self.w._set('rename_folder', state['folder'])
                load_files(); refresh()

        pick.bind('<Button-1>', choose)
        apply_btn.bind('<Button-1>', do_apply)
        load_files()
        refresh()


    # ── Speed test tab (v2.14) ──
    def _tab_speedtest(self):
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, '⏰', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L.get('t_speedtest', 'Speed test'), fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        sub = tk.Label(self._content, text=L.get('st_sub', '') + '  '
                       + L.get('st_data', '').replace('{mb}', str(SpeedTest.max_mb())),
                       fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9),
                       justify='left', wraplength=500)
        sub.pack(side='top', anchor='w', padx=24, fill='x')
        sub.bind('<Configure>', lambda e: sub.configure(wraplength=max(200, e.width - 8)))
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))

        # a monthly data limit that is nearly used up deserves a warning first
        cap = float(self.w.cfg.get('data_cap_gb') or 0)
        usage = getattr(self.w, '_usage', None)
        if cap > 0 and usage is not None:
            up_, dn_ = usage.month()
            pct = (up_ + dn_) / (1024.0 ** 3) / cap * 100
            if pct >= 80:
                tk.Label(self._content, text='⚠  ' + L.get('st_cap_warn', '')
                         .replace('{pct}', f'{pct:.0f}'), fg=T['orange'], bg=T['bg'],
                         font=('Segoe UI', 9)).pack(side='top', anchor='w', padx=24, pady=(8, 0))

        # ── three result tiles ──
        tiles = tk.Frame(self._content, bg=T['bg'])
        tiles.pack(side='top', fill='x', padx=24, pady=(14, 4))
        vals = {}
        for key, label, colour in (('ping', L.get('st_ping', 'Ping'), T['magenta']),
                                   ('down', L.get('st_down', 'Download'), T['cyan']),
                                   ('up', L.get('st_up', 'Upload'), T['blue'])):
            card = tk.Frame(tiles, bg=T['panel'])
            card.pack(side='left', fill='both', expand=True, padx=(0, 8) if key != 'up' else 0)
            tk.Label(card, text=label, fg=colour, bg=T['panel'],
                     font=('Segoe UI', 9, 'bold')).pack(anchor='w', padx=12, pady=(10, 0))
            v = tk.Label(card, text='—', fg=T['text'], bg=T['panel'],
                         font=('Segoe UI', 22, 'bold'))
            v.pack(anchor='w', padx=12)
            u = tk.Label(card, text='ms' if key == 'ping' else 'Mbps', fg=T['muted'],
                         bg=T['panel'], font=('Segoe UI', 9))
            u.pack(anchor='w', padx=12, pady=(0, 10))
            vals[key] = (v, u)

        bar = tk.Frame(self._content, bg=T['bg2'], height=6)
        bar.pack(side='top', fill='x', padx=24, pady=(8, 0))
        fill = tk.Frame(bar, bg=T['cyan'], height=6)
        status = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 9))
        status.pack(side='top', anchor='w', padx=24, pady=(6, 0))
        btn = tk.Label(self._content, text='▶  ' + L.get('st_start', 'Start test'),
                       fg=T['bg'], bg=T['cyan'], font=('Segoe UI', 10, 'bold'),
                       padx=18, pady=7, cursor='hand2')
        btn.pack(side='top', anchor='w', padx=24, pady=(10, 4))

        hist_box = tk.Frame(self._content, bg=T['bg'])
        hist_box.pack(side='top', fill='x', padx=24, pady=(12, 0))

        def show_history():
            for ch in hist_box.winfo_children():
                ch.destroy()
            items = [r for r in (self.w.cfg.get('speedtest_history') or [])
                     if isinstance(r, dict) and 'down' in r]
            if not items:
                return
            tk.Label(hist_box, text=L.get('st_recent', 'Recent results'), fg=T['text'],
                     bg=T['bg'], font=('Segoe UI', 10, 'bold')).pack(anchor='w')
            for r in items[:5]:
                when = time.strftime('%d/%m %H:%M', time.localtime(r.get('ts', 0)))
                tk.Label(hist_box, font=('Consolas', 9), fg=T['muted'], bg=T['bg'],
                         text=f"{when}   ↓ {r['down']:>6.1f}   ↑ {r.get('up', 0):>6.1f} Mbps"
                              f"   {L.get('st_ping', 'Ping')} {r.get('ping', 0):.0f} ms"
                         ).pack(anchor='w')

        state = {'test': None}
        PHASE = {'ping': L.get('st_ph_ping', 'Measuring latency…'),
                 'down': L.get('st_ph_down', 'Measuring download…'),
                 'up': L.get('st_ph_up', 'Measuring upload…')}
        STEP = {'ping': 0, 'down': 1, 'up': 2}

        def apply(d):
            if not status.winfo_exists():
                return
            ph = d.get('phase')
            if ph in PHASE:
                status.config(text=PHASE[ph], fg=T['muted'])
                frac = (STEP[ph] + float(d.get('progress', 0))) / 3.0
                fill.place(x=0, y=0, relwidth=max(0.01, min(1.0, frac)), height=6)
                if ph == 'ping' and d.get('ping') is not None:
                    vals['ping'][0].config(text=f"{d['ping']:.0f}")
                    vals['ping'][1].config(text=f"ms  ·  {L.get('st_jitter', 'jitter')} "
                                                f"{d['jitter']:.0f} ms")
                if ph in ('down', 'up') and d.get('mbps') is not None:
                    vals[ph][0].config(text=f"{d['mbps']:.0f}")
            elif ph == 'done':
                r = d['result']
                fill.place(x=0, y=0, relwidth=1.0, height=6)
                vals['down'][0].config(text=f"{r['down']:.0f}")
                vals['up'][0].config(text=f"{r['up']:.0f}")
                done_txt = L.get('st_done', 'Done.').replace('{mb}', f"{r['used'] / 1e6:.0f}")
                if r.get('colo'):
                    done_txt += f"  ·  Cloudflare {r['colo']}"
                status.config(text=done_txt, fg=T['green'])
                hist = [r] + [x for x in (self.w.cfg.get('speedtest_history') or [])
                              if isinstance(x, dict)][:4]
                self.w._set('speedtest_history', hist)
                show_history()
                finish()
            elif ph == 'error':
                err = d.get('error', 'network')
                msg = {'busy': L.get('st_err_busy', ''),
                       'cancelled': L.get('st_cancelled', 'Cancelled.')}.get(
                           err, L.get('st_err_net', ''))
                status.config(text=msg, fg=T['muted'] if err == 'cancelled' else T['orange'])
                finish()

        inbox = queue.SimpleQueue()
        def on_update(d):
            # called from the test's threads - queued for the UI thread,
            # which _ui_pump drains (a worker must not call Tk itself)
            inbox.put(lambda: apply(d))

        def finish():
            state['test'] = None
            if btn.winfo_exists():
                btn.config(text='▶  ' + L.get('st_again', 'Run again'), bg=T['cyan'])

        def start(_e=None):
            t = state['test']
            if t is not None:                      # the button doubles as Cancel
                t.cancel()
                return
            for v, _u in vals.values():
                v.config(text='—')
            vals['ping'][1].config(text='ms')
            fill.place(x=0, y=0, relwidth=0.01, height=6)
            btn.config(text='■  ' + L.get('st_cancel', 'Cancel'), bg=T['orange'])
            t = SpeedTest(on_update)
            state['test'] = t
            t.start()
            _ui_pump(self._win, inbox, t.is_alive)

        btn.bind('<Button-1>', start)
        # leaving the tab (or closing Settings) must not leave a test running
        def _stop_on_leave(e):
            if e.widget is btn and state['test'] is not None:
                state['test'].cancel()
        btn.bind('<Destroy>', _stop_on_leave, add='+')
        show_history()

    # ── What's filling the disk? (v2.15) ──
    def _tool_header(self, icon, title_key, title_def, sub=''):
        """Title + "← Tools" link + optional subtitle, as the speed test has."""
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, icon, T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L.get(title_key, title_def), fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        if sub:
            s = tk.Label(self._content, text=sub, fg=T['muted'], bg=T['bg'],
                         font=('Segoe UI', 9), justify='left', wraplength=500)
            s.pack(side='top', anchor='w', padx=24, fill='x')
            s.bind('<Configure>', lambda e: s.configure(wraplength=max(200, e.width - 8)))
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))

    def _tab_diskusage(self):
        T = self.T; L = self.L
        self._tool_header('🔍', 't_diskusage', "What's filling the disk?", L.get('du_sub', ''))

        # ── what to scan ──
        pick = tk.Frame(self._content, bg=T['bg'])
        pick.pack(side='top', fill='x', padx=24, pady=(10, 4))
        drives = []
        try:
            for p in psutil.disk_partitions(all=False):
                if 'cdrom' in (p.opts or '') or not p.fstype:
                    continue
                try:
                    u = psutil.disk_usage(p.mountpoint)
                except OSError:
                    continue
                drives.append((p.mountpoint, u))
        except Exception as _swallowed:
            _note('CustomizeWindow._tab_diskusage', _swallowed)

        status = tk.Label(self._content, text=L.get('du_pick', ''), fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 9), anchor='w', justify='left')
        status.pack(side='top', fill='x', padx=24, pady=(2, 0))
        crumbs = tk.Frame(self._content, bg=T['bg'])
        crumbs.pack(side='top', fill='x', padx=24, pady=(6, 0))
        canvas, body = self._scroll_area(pady=6)

        state = {'scan': None, 'cwd': None, 'view': 'folders', 'poll': None}

        def btn(parent, text, cmd, accent=False):
            b = tk.Label(parent, text=text, fg=(T['bg'] if accent else T['text']),
                         bg=(T['cyan'] if accent else T['panel']), font=('Segoe UI', 9),
                         padx=12, pady=5, cursor='hand2')
            b.bind('<Button-1>', lambda e: cmd())
            return b

        def pick_folder():
            from tkinter import filedialog
            d = filedialog.askdirectory(parent=self._win)
            if d:
                start(os.path.normpath(d))
        # drives three to a row, then "Folder…" as the next cell: with four
        # or more drives a single row ran off the window and hid the rest
        dgrid = tk.Frame(pick, bg=T['bg']); dgrid.pack(side='left', anchor='n')
        cells = [(f"{mp.rstrip(chr(92))}  {_human_bytes(u.used)} / {_human_bytes(u.total)}",
                  (lambda m=mp: start(m))) for mp, u in drives]
        cells.append(('📁  ' + L.get('du_folder', 'Folder…'), pick_folder))
        for i, (label, cmd) in enumerate(cells):
            btn(dgrid, label, cmd).grid(row=i // 3, column=i % 3, padx=(0, 6),
                                        pady=(0, 4), sticky='w')

        def open_in_explorer(path, select=False):
            try:
                if select:
                    subprocess.Popen([_explorer_exe(), '/select,', path])
                else:
                    os.startfile(path)
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_diskusage.open', _swallowed)

        def start(root):
            old = state['scan']
            if old is not None:
                old.cancel()
            sc = _DiskScanner(root)
            state.update(scan=sc, cwd=sc.root, view='folders')
            for ch in body.winfo_children():
                ch.destroy()
            for ch in crumbs.winfo_children():
                ch.destroy()
            sc.start()
            poll()

        def poll():
            sc = state['scan']
            if sc is None or not status.winfo_exists():
                return
            if not sc.done:
                cur = sc.current
                if len(cur) > 70:
                    cur = '…' + cur[-69:]
                status.config(fg=T['muted'], text=L.get('du_scanning', 'Scanning… {n} files · {size}')
                              .replace('{n}', f'{sc.files:,}').replace('{size}', _human_bytes(sc.bytes))
                              + '\n' + cur)
                state['poll'] = self._win.after(200, poll)
                return
            if sc.cancelled:
                return
            bits = [L.get('du_done', '{size} in {n} files · {s} s')
                    .replace('{size}', _human_bytes(sc.bytes)).replace('{n}', f'{sc.files:,}')
                    .replace('{s}', f'{sc.secs:.0f}')]
            if sc.cloud:
                bits.append(L.get('du_cloud', '').replace('{size}', _human_bytes(sc.cloud)))
            if sc.denied:
                bits.append(L.get('du_skipped', '').replace('{n}', str(sc.denied)))
            status.config(text='\n'.join(b for b in bits if b), fg=T['text'])
            render()

        def go(path):
            state['cwd'] = path
            state['view'] = 'folders'
            render()

        def render():
            sc = state['scan']
            if sc is None or not sc.done:
                return
            for ch in body.winfo_children():
                ch.destroy()
            for ch in crumbs.winfo_children():
                ch.destroy()
            cwd = state['cwd']
            # breadcrumb: root › sub › sub (each clickable)
            parts = []
            p = cwd
            while True:
                parts.append(p)
                if p == sc.root:
                    break
                parent = os.path.dirname(p)
                if parent == p or parent not in sc.nodes:
                    break
                p = parent
            for i, p in enumerate(reversed(parts)):
                name = p if p == sc.root else os.path.basename(p)
                last = (i == len(parts) - 1)
                lb = tk.Label(crumbs, text=name, fg=(T['text'] if last else T['cyan']), bg=T['bg'],
                              font=('Segoe UI', 9, 'bold' if last else 'normal'),
                              cursor='' if last else 'hand2')
                lb.pack(side='left')
                if not last:
                    lb.bind('<Button-1>', lambda e, q=p: go(q))
                    tk.Label(crumbs, text=' › ', fg=T['muted'], bg=T['bg'],
                             font=('Segoe UI', 9)).pack(side='left')
            tog = tk.Frame(crumbs, bg=T['bg']); tog.pack(side='right')
            for mode, lbl in (('folders', L.get('du_folders', 'Folders')),
                              ('files', L.get('du_largest', 'Largest files'))):
                on = state['view'] == mode
                b = tk.Label(tog, text=lbl, cursor='hand2', padx=10, pady=2,
                             font=('Segoe UI', 9, 'bold' if on else 'normal'),
                             bg=(T['cyan'] if on else T['panel']),
                             fg=('#0d1117' if on else T['muted']))
                b.pack(side='left', padx=1)
                b.bind('<Button-1>', lambda e, m=mode: (state.update(view=m), render()))
            openb = tk.Label(tog, text='↗', fg=T['cyan'], bg=T['bg'], font=('Segoe UI', 10),
                             padx=8, cursor='hand2')
            openb.pack(side='left')
            openb.bind('<Button-1>', lambda e: open_in_explorer(cwd))

            if state['view'] == 'files':
                items = [(sz, path, os.path.basename(path), os.path.dirname(path))
                         for sz, path in sc.largest_files(50)]
                for sz, path, name, where in items:
                    row_(sz, sc.bytes or 1, '📄', name, where,
                         lambda q=path: open_in_explorer(q, True))
                return
            node = sc.nodes.get(cwd)
            if not node:
                return
            total = node[1] or 1
            entries = [(sc.nodes[c][1], c) for c in node[4] if c in sc.nodes]
            entries.sort(reverse=True)
            if cwd != sc.root:
                up = tk.Label(body, text='⬑  ' + L.get('du_up', 'Up'), fg=T['cyan'],
                              bg=T['bg'], font=('Segoe UI', 9), cursor='hand2')
                up.pack(anchor='w', pady=(0, 4))
                up.bind('<Button-1>', lambda e: go(os.path.dirname(cwd)))
            shown = entries[:60]
            if node[0]:
                shown.append((node[0], None))
                shown.sort(key=lambda x: -x[0])
            for sz, path in shown:
                if path is None:
                    row_(sz, total, '🗎', L.get('du_files_here', 'Files in this folder'),
                         f'{node[2]:,}', None)
                else:
                    n = sc.nodes[path]
                    row_(sz, total, '📁', os.path.basename(path), f'{n[3]:,}',
                         (lambda q=path: go(q)) if n[4] or n[2] else None,
                         lambda q=path: open_in_explorer(q))
            try:
                canvas.yview_moveto(0)
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_diskusage.render', _swallowed)

        def row_(size, whole, icon, name, detail, on_click, on_open=None):
            r = tk.Frame(body, bg=T['panel'])
            r.pack(fill='x', pady=1)
            pct = (size / float(whole) * 100.0) if whole else 0.0
            tk.Label(r, text=icon, fg=T['muted'], bg=T['panel'], font=('Segoe UI', 10),
                     width=2).pack(side='left', padx=(8, 2), pady=4)
            nm = tk.Label(r, text=name[:44], fg=T['text'], bg=T['panel'], font=('Segoe UI', 9),
                          anchor='w', width=30)
            nm.pack(side='left')
            bar = tk.Canvas(r, width=120, height=10, bg=T['bg2'], highlightthickness=0, bd=0)
            bar.pack(side='left', padx=6)
            colour = T['red'] if pct >= 40 else (T['orange'] if pct >= 15 else T['cyan'])
            bar.create_rectangle(0, 0, max(1, int(120 * min(pct, 100) / 100)), 10,
                                 fill=colour, width=0)
            tk.Label(r, text=_human_bytes(size), fg=T['text'], bg=T['panel'],
                     font=('Segoe UI', 9, 'bold'), width=9, anchor='e').pack(side='left')
            tk.Label(r, text=f'{pct:4.1f}%', fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 8), width=6, anchor='e').pack(side='left')
            tk.Label(r, text=str(detail)[:60], fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 8), anchor='w').pack(side='left', padx=(8, 4),
                                                            fill='x', expand=True)
            if on_open is not None:
                ob = tk.Label(r, text='↗', fg=T['cyan'], bg=T['panel'],
                              font=('Segoe UI', 10), padx=8, cursor='hand2')
                ob.pack(side='right')
                ob.bind('<Button-1>', lambda e: on_open())
            if on_click is not None:
                for w_ in (r, nm, bar):
                    w_.configure(cursor='hand2')
                    w_.bind('<Button-1>', lambda e: on_click())
                r.bind('<Enter>', lambda e: nm.config(fg=T['cyan']))
                r.bind('<Leave>', lambda e: nm.config(fg=T['text']))

        # leaving the tab (or closing Settings) stops the scan and frees the tree
        def _stop_on_leave(e):
            if e.widget is not status:
                return
            sc = state.get('scan')
            if sc is not None:
                sc.cancel()
            state['scan'] = None
            try:
                self._win.after(1500, _trim_working_set)
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_diskusage._stop_on_leave', _swallowed)
        status.bind('<Destroy>', _stop_on_leave, add='+')

    # ── Battery health (v2.15) ──
    def _tab_battery(self):
        T = self.T; L = self.L
        self._tool_header('🔋', 't_batthealth', 'Battery health', L.get('bh_sub', ''))
        canvas, body = self._scroll_area(pady=8)
        loading = tk.Label(body, text='⏳  ' + L.get('bh_loading', 'Reading the battery report…'),
                           fg=T['cyan'], bg=T['bg'], font=('Segoe UI', 10))
        loading.pack(anchor='w', pady=10)

        def kv(parent, k, v, colour=None):
            r = tk.Frame(parent, bg=T['panel']); r.pack(fill='x', padx=14, pady=1)
            tk.Label(r, text=k, fg=T['muted'], bg=T['panel'], font=('Segoe UI', 9),
                     width=22, anchor='w').pack(side='left')
            tk.Label(r, text=v, fg=colour or T['text'], bg=T['panel'],
                     font=('Segoe UI', 9, 'bold'), anchor='w').pack(side='left')

        def cap(mwh, relative):
            if mwh is None:
                return '—'
            return f'{mwh}' if relative else f'{mwh / 1000:.1f} Wh'

        def show(rep):
            if not loading.winfo_exists():
                return
            loading.destroy()
            if rep is None:
                tk.Label(body, text=L.get('bh_err', ''), fg=T['orange'], bg=T['bg'],
                         font=('Segoe UI', 10)).pack(anchor='w', pady=10)
                return
            bats = [b for b in rep['batteries'] if b.get('design') and b.get('full')]
            if not bats:
                tk.Label(body, text=L.get('bh_none', 'No battery found.'), fg=T['muted'],
                         bg=T['bg'], font=('Segoe UI', 10)).pack(anchor='w', pady=10)
            for b in bats:
                health = max(0.0, min(100.0, b['full'] / float(b['design']) * 100.0))
                colour = T['green'] if health >= 80 else (T['orange'] if health >= 60 else T['red'])
                verdict = L.get('bh_good' if health >= 80 else ('bh_fair' if health >= 60 else 'bh_poor'), '')
                try:
                    self.w._batt_health = int(round(health))
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_battery.show', _swallowed)
                card = tk.Frame(body, bg=T['panel']); card.pack(fill='x', pady=(0, 10))
                head = tk.Frame(card, bg=T['panel']); head.pack(fill='x', padx=14, pady=(12, 2))
                tk.Label(head, text=L.get('bh_health', 'Health'), fg=T['muted'], bg=T['panel'],
                         font=('Segoe UI', 9)).pack(anchor='w')
                big = tk.Frame(head, bg=T['panel']); big.pack(anchor='w')
                tk.Label(big, text=f'{health:.0f}%', fg=colour, bg=T['panel'],
                         font=('Segoe UI', 26, 'bold')).pack(side='left')
                tk.Label(big, text='  ' + verdict, fg=colour, bg=T['panel'],
                         font=('Segoe UI', 10)).pack(side='left', pady=(10, 0))
                meter = tk.Canvas(card, height=8, bg=T['bg2'], highlightthickness=0, bd=0)
                meter.pack(fill='x', padx=14, pady=(2, 10))
                meter.bind('<Configure>', lambda e, c=meter, h=health, col=colour: (
                    c.delete('all'),
                    c.create_rectangle(0, 0, int(e.width * h / 100), 8, fill=col, width=0)))
                kv(card, L.get('bh_design', 'Design capacity'), cap(b['design'], b['relative']))
                kv(card, L.get('bh_full', 'Full charge capacity'), cap(b['full'], b['relative']))
                kv(card, L.get('bh_wear', 'Wear'), f'{100 - health:.0f}%')
                if b.get('cycles'):
                    kv(card, L.get('bh_cycles', 'Charge cycles'), f"{b['cycles']:,}")
                name = ' · '.join(x for x in (b.get('maker'), b.get('id'), b.get('chem')) if x)
                if name:
                    kv(card, L.get('bh_model', 'Battery'), name[:48])
                tk.Frame(card, bg=T['panel'], height=10).pack()

            hist = rep.get('history') or []
            if len(hist) >= 2:
                card = tk.Frame(body, bg=T['panel']); card.pack(fill='x', pady=(0, 10))
                tk.Label(card, text=L.get('bh_history', 'Capacity over time'), fg=T['cyan'],
                         bg=T['panel'], font=('Segoe UI', 10, 'bold')).pack(
                             anchor='w', padx=14, pady=(10, 2))
                note = tk.Label(card, text='', fg=T['muted'], bg=T['panel'], font=('Segoe UI', 8))
                note.pack(anchor='w', padx=14)
                cv = tk.Canvas(card, height=90, bg=T['panel'], highlightthickness=0, bd=0)
                cv.pack(fill='x', padx=14, pady=(4, 12))
                pts = [(d, full / float(design) * 100.0) for d, full, design, _c in hist]
                lo = max(0.0, min(p for _d, p in pts) - 5)
                hi = max(100.0, max(p for _d, p in pts))
                note.config(text=f"{pts[0][0]}  →  {pts[-1][0]}   ·   "
                                 f"{pts[0][1]:.0f}%  →  {pts[-1][1]:.0f}%")

                def draw(e=None, pts=pts, lo=lo, hi=hi, cv=cv):
                    cv.delete('all')
                    w, h = cv.winfo_width(), cv.winfo_height()
                    if w < 10:
                        return
                    for f in (0.0, 0.5, 1.0):
                        y = 4 + (h - 8) * f
                        cv.create_line(0, y, w, y, fill=T['line'])
                        cv.create_text(2, y, anchor='w', fill=T['muted'], font=('Segoe UI', 7),
                                       text=f'{hi - (hi - lo) * f:.0f}%')
                    xy = []
                    for i, (_d, p) in enumerate(pts):
                        x = 30 + (w - 34) * i / float(len(pts) - 1)
                        y = 4 + (h - 8) * (hi - p) / float(hi - lo or 1)
                        xy += [x, y]
                    cv.create_line(*xy, fill=T['green'], width=2, smooth=True)
                cv.bind('<Configure>', draw)

            row = tk.Frame(body, bg=T['bg']); row.pack(fill='x', pady=(4, 0))
            sv = tk.Label(row, text='💾  ' + L.get('bh_report', 'Save the full Windows battery report'),
                          fg=T['cyan'], bg=T['panel'], font=('Segoe UI', 9), padx=12, pady=6,
                          cursor='hand2')
            sv.pack(side='left')
            res = tk.Label(row, text='', fg=T['muted'], bg=T['bg'], font=('Segoe UI', 8))
            res.pack(side='left', padx=8)

            def done(path):
                if res.winfo_exists():
                    res.config(text=(path or L.get('bh_err', '')),
                               fg=T['muted'] if path else T['orange'])
            sv.bind('<Button-1>', lambda e: (res.config(text='⏳'), self._save_battery_report(done)))

        inbox = queue.SimpleQueue()
        def _bg():
            try:
                rep = battery_report()
            except Exception as e:
                _note('CustomizeWindow._tab_battery', e)
                rep = None
            inbox.put(lambda: show(rep))
        t = threading.Thread(target=_bg, daemon=True, name='BattHealth')
        t.start()
        _ui_pump(self._win, inbox, t.is_alive)

    # ── History tab (v2.12) ──
    HIST_RANGES = (('1h', 3600), ('24h', 86400), ('7d', 604800))

    def _hist_columns(self, rows, t0, t1, width, idx):
        """Bucket rows into one column per pixel.

        Returns {x: (avg, peak)} with x only present where data exists, so a
        stretch when PulseDeck was not running simply has no columns and reads
        as a gap instead of a straight line drawn across it.
        """
        if width < 2 or t1 <= t0:
            return {}
        acc = {}
        span = float(t1 - t0)
        for r in rows:
            v = r[idx]
            if v is None or v < 0:
                continue
            x = int((r[0] - t0) / span * (width - 1))
            if x < 0 or x >= width:
                continue
            a = acc.get(x)
            if a is None:
                acc[x] = [v, 1, v]
            else:
                a[0] += v; a[1] += 1
                if v > a[2]: a[2] = v
        return {x: (a[0] / a[1], a[2]) for x, a in acc.items()}

    def _hist_draw(self, cv, rows, t0, t1, idx, color, peak_color,
                   scale=None, idx2=None, color2=None):
        """Draw one chart. scale=None auto-scales (network), otherwise 0-100."""
        T = self.T
        cv.delete('all')
        w = cv.winfo_width(); h = cv.winfo_height()
        if w < 4 or h < 4:
            return
        for f in (0.25, 0.5, 0.75):
            y = h - h * f
            cv.create_line(0, y, w, y, fill=T['line'])
        cols = self._hist_columns(rows, t0, t1, w, idx)
        cols2 = self._hist_columns(rows, t0, t1, w, idx2) if idx2 is not None else {}
        top = scale
        if top is None:
            peaks = [c[1] for c in cols.values()] + [c[1] for c in cols2.values()]
            top = max(peaks) if peaks else 0
            top = top or 1
        for x, (avg, peak) in sorted(cols.items()):
            ay = h - min(1.0, avg / top) * h
            py = h - min(1.0, peak / top) * h
            if py < ay - 1:
                cv.create_line(x, py, x, ay, fill=peak_color)
            cv.create_line(x, ay, x, h, fill=color)
        for x, (avg, _pk) in sorted(cols2.items()):
            ay = h - min(1.0, avg / top) * h
            cv.create_line(x, ay, x, min(h, ay + 2), fill=color2)
        return top

    def _tab_history(self):
        T = self.T; L = self.L
        self._section('🕘  ' + L.get('history', 'History'))
        hist = getattr(self.w, '_history', None)
        usage = getattr(self.w, '_usage', None)

        # ── range selector ──
        bar = tk.Frame(self._content, bg=T['bg'])
        bar.pack(fill='x', padx=24, pady=(10, 2))
        cur = self.w.cfg.get('hist_range', '24h')
        if cur not in [r[0] for r in self.HIST_RANGES]:
            cur = '24h'
        btns = {}

        def pick(code):
            self.w._set('hist_range', code)
            for c, b in btns.items():
                on = (c == code)
                b.config(bg=T['panel'] if on else T['bg2'],
                         fg=T['cyan'] if on else T['muted'])
            redraw()

        for code, _secs in self.HIST_RANGES:
            on = (code == cur)
            b = tk.Label(bar, text=' ' + L.get('hist_' + code, code) + ' ',
                         fg=T['cyan'] if on else T['muted'],
                         bg=T['panel'] if on else T['bg2'],
                         font=('Segoe UI', 9), padx=12, pady=5, cursor='hand2')
            b.pack(side='left', padx=(0, 6))
            b.bind('<Button-1>', lambda e, c=code: pick(c))
            btns[code] = b

        note = tk.Label(self._content, text=L.get('hist_gap_note', '') + '  '
                        + L.get('hist_hover', ''), fg=T['muted'], wraplength=480, justify='left',
                        bg=T['bg'], font=('Segoe UI', 8))
        note.pack(anchor='w', padx=24, fill='x')
        note.bind('<Configure>',
                  lambda e: note.configure(wraplength=max(200, e.width - 8)))

        # ── scrollable body ──
        canvas, body = self._scroll_area(pady=6)

        empty = tk.Label(body, text=L.get('hist_collecting', ''), fg=T['muted'],
                         bg=T['bg'], font=('Segoe UI', 9), wraplength=520,
                         justify='left')

        charts = []      # [(canvas, idx, color, peak, scale, stat_label, idx2, color2)]

        def chart(title, color, peak_color, idx, scale=100, idx2=None, color2=None):
            card = tk.Frame(body, bg=T['panel'])
            card.pack(fill='x', pady=(0, 10))
            head = tk.Frame(card, bg=T['panel']); head.pack(fill='x', padx=12, pady=(8, 2))
            tk.Label(head, text=title, fg=color, bg=T['panel'],
                     font=('Segoe UI', 10, 'bold')).pack(side='left')
            stat = tk.Label(head, text='', fg=T['muted'], bg=T['panel'],
                            font=('Segoe UI', 9))
            stat.pack(side='right')
            cv = tk.Canvas(card, bg=T['panel'], height=78, highlightthickness=0, bd=0)
            cv.pack(fill='x', padx=12, pady=(0, 10))
            charts.append((cv, idx, color, peak_color, scale, stat, idx2, color2))
            cv.bind('<Configure>', lambda e: redraw())
            cv.bind('<Motion>', lambda e, c=cv, i=idx, st=stat: hover(e, c, i, st))
            cv.bind('<Leave>', lambda e, c=cv, st=stat: unhover(c, st))
            return cv

        view = {'rows': [], 't0': 0.0, 't1': 1.0, 'secs': 86400, 'summary': {}}

        def _clock(ts):
            # 1 h / 24 h: time of day is enough; 7 d also needs the date.
            # Numeric formats only, so no weekday names to translate.
            fmt = '%d/%m %H:%M' if view['secs'] > 86400 else '%H:%M'
            return time.strftime(fmt, time.localtime(ts))

        def hover(e, cv, idx, stat):
            rows = view['rows']
            w_ = cv.winfo_width()
            if not rows or w_ < 4:
                return
            span = view['t1'] - view['t0']
            ts = view['t0'] + e.x / float(w_ - 1) * span
            # nearest row; one minute per row, so beyond a column's width is a gap
            import bisect
            keys = view['keys']
            i = bisect.bisect_left(keys, ts)
            cands = [j for j in (i - 1, i) if 0 <= j < len(rows)]
            j = min(cands, key=lambda k: abs(keys[k] - ts)) if cands else None
            tol = max(90.0, span / w_ * 1.5)
            cv.delete('hover')
            cv.create_line(e.x, 0, e.x, cv.winfo_height(), fill=T['text'],
                           dash=(2, 2), tags='hover')
            if j is None or abs(keys[j] - ts) > tol:
                stat.config(text=f"{_clock(ts)}  ·  {L.get('hist_nodata', 'no data')}",
                            fg=T['muted'])
                return
            r = rows[j]
            txt, colour = _clock(r[0]), T['text']
            if idx == 1:
                txt += (f"  ·  {L.get('hist_avg', 'avg')} {r[1]}%"
                        f"  ·  {L.get('hist_peak', 'peak')} {r[2]}%")
            elif idx == 3:
                txt += f"  ·  {r[3]}%"
            elif idx == 4:
                txt += f"  ·  {r[4]}%" if r[4] >= 0 else '  ·  —'
            else:
                txt += f"  ·  ↓ {_human_bytes(r[6])}  ↑ {_human_bytes(r[5])}"
            who = hist.culprit_at(r[0]) if hist else None
            if who:
                if idx == 1 and who.get('c'):
                    txt += f"  ·  ⚠ {who['c'][0][:28]} {who['c'][1]}%"
                    colour = T['orange']
                elif idx == 3 and who.get('r'):
                    txt += f"  ·  ⚠ {who['r'][0][:28]} {_human_bytes(who['r'][1] * 1048576)}"
                    colour = T['green']
            stat.config(text=txt, fg=colour)

        def unhover(cv, stat):
            cv.delete('hover')
            stat.config(text=view['summary'].get(str(cv), ''), fg=T['muted'])

        chart(L.get('hist_cpu', 'CPU'), T['orange'], '#7a4a1e', 1)
        chart(L.get('hist_ram', 'RAM'), T['green'],  '#1e5a2a', 3)
        chart(L.get('hist_gpu', 'GPU'), T['magenta'], '#5a2a7a', 4)
        chart(L.get('hist_net', 'Network'), T['cyan'], '#1e5a6e', 6,
              scale=None, idx2=5, color2=T['blue'])

        # ── connection: ping, packet loss, outages (v2.15) ──
        draw_conn = self._conn_card(body, view, _clock)

        # ── data usage ──
        self._usage_section(body, usage)

        def redraw():
            if hist is None:
                return
            secs = dict(self.HIST_RANGES)[self.w.cfg.get('hist_range', '24h')]
            rows = hist.since(secs)
            if not rows:
                empty.pack(anchor='w', padx=4, pady=(4, 10), before=charts[0][0].master)
            else:
                empty.pack_forget()
            t1 = time.time(); t0 = t1 - secs
            view.update(rows=rows, keys=[r[0] for r in rows], t0=t0, t1=t1, secs=secs)
            for cv, idx, color, peak, scale, stat, idx2, color2 in charts:
                self._hist_draw(cv, rows, t0, t1, idx, color, peak,
                                scale=scale, idx2=idx2, color2=color2)
                # a small marker over every minute with a named culprit, so
                # it is obvious where hovering will explain a spike
                kind = {1: 'c', 3: 'r'}.get(idx)
                if kind and hist is not None and hist.culprits:
                    w_ = cv.winfo_width()
                    if w_ > 4:
                        for r in rows:
                            who = hist.culprits.get(r[0])
                            if who and who.get(kind):
                                x = int((r[0] - t0) / float(t1 - t0) * (w_ - 1))
                                cv.create_oval(x - 2, 1, x + 2, 5, fill=color, outline='')
                vals = [r[idx] for r in rows if r[idx] is not None and r[idx] >= 0]
                if not vals:
                    stat.config(text=L.get('hist_gpu_off', '') if idx == 4 else '—')
                    view['summary'][str(cv)] = stat.cget('text')
                elif scale is None:
                    dn = sum(r[6] for r in rows); up = sum(r[5] for r in rows)
                    stat.config(text=f"↓ {_human_bytes(dn)}   ↑ {_human_bytes(up)}")
                    view['summary'][str(cv)] = stat.cget('text')
                else:
                    pk = max(r[idx + 1] for r in rows) if idx == 1 else max(vals)
                    stat.config(text=f"{L.get('hist_avg','avg')} {sum(vals)/len(vals):.0f}%"
                                     f"   {L.get('hist_peak','peak')} {pk:.0f}%")
                view['summary'][str(cv)] = stat.cget('text')
            try:
                draw_conn()
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_history.redraw', _swallowed)

        self._win.after(60, redraw)

    # ── Connection quality + outages (v2.15) ──
    def _conn_card(self, body, view, clock):
        """History card: ping per minute, packet loss, and outages as shaded
        spans, with the latest outages listed underneath. Returns the draw
        function for the History tab's redraw()."""
        T = self.T; L = self.L
        card = tk.Frame(body, bg=T['panel'])
        card.pack(fill='x', pady=(0, 10))
        head = tk.Frame(card, bg=T['panel']); head.pack(fill='x', padx=12, pady=(8, 2))
        tk.Label(head, text=L.get('cn_title', 'Connection'), fg=T['blue'], bg=T['panel'],
                 font=('Segoe UI', 10, 'bold')).pack(side='left')
        stat = tk.Label(head, text='', fg=T['muted'], bg=T['panel'], font=('Segoe UI', 9))
        stat.pack(side='right')
        cv = tk.Canvas(card, bg=T['panel'], height=78, highlightthickness=0, bd=0)
        cv.pack(fill='x', padx=12, pady=(0, 4))
        olist = tk.Frame(card, bg=T['panel']); olist.pack(fill='x', padx=12)
        foot = tk.Frame(card, bg=T['panel']); foot.pack(fill='x', padx=12, pady=(4, 8))
        var = tk.BooleanVar(value=bool(self.w.cfg.get('conn_monitor', True)))

        def toggle():
            self.w._set_conn_monitor(var.get())
            draw()
        tk.Checkbutton(foot, text=' ' + L.get('cn_monitor', 'Monitor the connection'),
                       variable=var, command=toggle, fg=T['text'], bg=T['panel'],
                       selectcolor=T['bg2'], activebackground=T['panel'],
                       activeforeground=T['text'], font=('Segoe UI', 9), bd=0,
                       highlightthickness=0).pack(anchor='w')
        hint = tk.Label(foot, text=L.get('cn_hint', ''), fg=T['muted'], bg=T['panel'],
                        font=('Segoe UI', 8), justify='left', wraplength=480)
        hint.pack(anchor='w', fill='x')
        hint.bind('<Configure>', lambda e: hint.configure(wraplength=max(200, e.width - 8)))
        cview = {'rows': [], 'keys': [], 'outs': [], 'summary': ''}

        def dur(secs):
            secs = int(secs)
            if secs < 90:
                return L.get('cn_sec', '{s} s').replace('{s}', str(secs))
            if secs < 5400:
                return L.get('cn_min', '{m} min').replace('{m}', str(int(round(secs / 60.0))))
            return f'{secs // 3600}h {(secs % 3600) // 60:02d}m'

        def cause(o):
            return L.get('cn_cause_local' if o['c'] == 'local' else 'cn_cause_net', '')

        def draw(_e=None):
            cv.delete('all')
            for ch in olist.winfo_children():
                ch.destroy()
            conn = getattr(self.w, '_conn', None)
            w, h = cv.winfo_width(), cv.winfo_height()
            if w < 4:
                return
            t0, t1 = view.get('t0', 0.0), view.get('t1', 1.0)
            secs = view.get('secs', 86400)
            span = float(t1 - t0) or 1.0
            for f in (0.25, 0.5, 0.75):
                cv.create_line(0, h - h * f, w, h - h * f, fill=T['line'])
            if conn is None:
                stat.config(text=L.get('usage_cap_off', 'Off'))
                cview.update(rows=[], keys=[], outs=[], summary=stat.cget('text'))
                return
            rows = conn.quality_since(secs)
            outs = conn.outages_since(secs)
            cview.update(rows=rows, keys=[r[0] for r in rows], outs=outs)

            def X(ts):
                return int((ts - t0) / span * (w - 1))
            for o in outs:
                x0 = max(0, X(o['s']))
                x1 = min(w - 1, X(o['e'] if o['e'] else t1))
                cv.create_rectangle(x0, 0, max(x1, x0 + 1), h, fill='#4a1c1c', width=0)
            # one column per pixel: average ping, worst loss
            cols = {}
            for ts, p, loss, _n in rows:
                x = X(ts)
                if not 0 <= x < w:
                    continue
                c = cols.setdefault(x, [0.0, 0, 0])
                if p >= 0:
                    c[0] += p; c[1] += 1
                c[2] = max(c[2], loss)
            pings = sorted(c[0] / c[1] for c in cols.values() if c[1])
            top = max(20.0, pings[int(len(pings) * 0.95)] * 1.3) if pings else 50.0
            for x, (psum, pn, loss) in cols.items():
                if pn:
                    y = h - min(1.0, (psum / pn) / top) * (h - 2)
                    cv.create_line(x, y, x, h, fill='#1e4a7a')
                    cv.create_line(x, y, x, min(h, y + 2), fill=T['blue'])
                if loss:
                    lh = max(2, int(min(1.0, loss / 1000.0) * h * 0.6))
                    cv.create_line(x, 0, x, lh, fill=T['red'])
            cv.create_text(2, 2, anchor='nw', fill=T['muted'], font=('Segoe UI', 7),
                           text=f'{top:.0f} ms')
            # summary
            ok_rows = [r for r in rows if r[1] >= 0]
            probes = sum(r[3] for r in rows)
            lost = sum(r[2] * r[3] / 1000.0 for r in rows)
            down_secs = sum((o['e'] or time.time()) - o['s'] for o in outs)
            if not rows and not outs:
                stat.config(text=L.get('cn_collect', '—'))
            else:
                parts = []
                if ok_rows:
                    avg = sum(r[1] * r[3] for r in ok_rows) / float(sum(r[3] for r in ok_rows))
                    parts.append(f"{L.get('cn_ping_avg', 'avg ping')} {avg:.0f} ms")
                if probes:
                    parts.append(f"{L.get('cn_loss', 'packet loss')} {lost / probes * 100:.1f}%")
                parts.append(L.get('cn_outages', '{n} outages').replace('{n}', str(len(outs)))
                             + (f' · {dur(down_secs)}' if outs else ''))
                stat.config(text='   '.join(parts))
            cview['summary'] = stat.cget('text')
            # latest outages, newest first
            if outs:
                tk.Label(olist, text=L.get('cn_recent', 'Recent outages'), fg=T['muted'],
                         bg=T['panel'], font=('Segoe UI', 8, 'bold')).pack(anchor='w')
            for o in sorted(outs, key=lambda o: -o['s'])[:6]:
                start = time.strftime('%d/%m %H:%M', time.localtime(o['s']))
                if o['e']:
                    end = time.strftime('%H:%M', time.localtime(o['e']))
                    txt = f"{start} – {end}   ·   {dur(o['e'] - o['s'])}   ·   {cause(o)}"
                    col = T['text']
                else:
                    txt = (f"{start}   ·   {L.get('cn_ongoing', 'ongoing')}   ·   {cause(o)}")
                    col = T['red']
                tk.Label(olist, text=txt, fg=col, bg=T['panel'],
                         font=('Consolas', 9)).pack(anchor='w')

        def hover(e):
            w = cv.winfo_width()
            if w < 4:
                return
            t0, t1 = view.get('t0', 0.0), view.get('t1', 1.0)
            span = float(t1 - t0) or 1.0
            ts = t0 + e.x / float(w - 1) * span
            cv.delete('hover')
            cv.create_line(e.x, 0, e.x, cv.winfo_height(), fill=T['text'], dash=(2, 2),
                           tags='hover')
            for o in cview['outs']:
                if o['s'] <= ts <= (o['e'] or time.time()):
                    stat.config(text=f"{clock(ts)}  ·  {L.get('cn_offline', 'Offline')} — "
                                     f"{cause(o)} ({dur((o['e'] or time.time()) - o['s'])})",
                                fg=T['red'])
                    return
            import bisect
            keys = cview['keys']
            i = bisect.bisect_left(keys, ts)
            cands = [j for j in (i - 1, i) if 0 <= j < len(keys)]
            j = min(cands, key=lambda k: abs(keys[k] - ts)) if cands else None
            if j is None or abs(keys[j] - ts) > max(90.0, span / w * 1.5):
                stat.config(text=f"{clock(ts)}  ·  {L.get('hist_nodata', 'no data')}", fg=T['muted'])
                return
            r = cview['rows'][j]
            txt = clock(r[0])
            txt += f"  ·  ping {r[1]} ms" if r[1] >= 0 else '  ·  ping —'
            txt += f"  ·  {L.get('cn_loss', 'packet loss')} {r[2] / 10.0:.1f}%"
            stat.config(text=txt, fg=T['red'] if r[2] >= 50 else T['text'])

        def unhover(_e):
            cv.delete('hover')
            stat.config(text=cview['summary'], fg=T['muted'])

        cv.bind('<Configure>', draw)
        cv.bind('<Motion>', hover)
        cv.bind('<Leave>', unhover)
        return draw

    # ── Data usage (v2.12) ──
    def _usage_section(self, body, usage):
        T = self.T; L = self.L
        if usage is None:
            return
        card = tk.Frame(body, bg=T['panel']); card.pack(fill='x', pady=(0, 12))
        tk.Label(card, text='💾  ' + L.get('usage_lbl', 'Data usage'), fg=T['cyan'],
                 bg=T['panel'], font=('Segoe UI', 10, 'bold')).pack(
                     anchor='w', padx=12, pady=(8, 4))

        def line(label, up, dn):
            r = tk.Frame(card, bg=T['panel']); r.pack(fill='x', padx=12, pady=1)
            tk.Label(r, text=label, fg=T['muted'], bg=T['panel'], font=('Segoe UI', 9),
                     width=18, anchor='w').pack(side='left')
            tk.Label(r, text=_human_bytes(up + dn), fg=T['text'], bg=T['panel'],
                     font=('Segoe UI', 9, 'bold'), width=10, anchor='w').pack(side='left')
            tk.Label(r, text=f"↓ {_human_bytes(dn)}", fg=T['cyan'], bg=T['panel'],
                     font=('Segoe UI', 9), width=12, anchor='w').pack(side='left')
            tk.Label(r, text=f"↑ {_human_bytes(up)}", fg=T['blue'], bg=T['panel'],
                     font=('Segoe UI', 9), anchor='w').pack(side='left')

        t_up, t_dn = usage.today()
        m_up, m_dn = usage.month()
        last30 = usage.recent_days(30)
        d_up = sum(d[1] for d in last30); d_dn = sum(d[2] for d in last30)
        line(L.get('usage_today', 'Today'), t_up, t_dn)
        line(L.get('usage_month', 'This month'), m_up, m_dn)
        line(L.get('usage_last30', 'Last 30 days'), d_up, d_dn)

        # 30-day bars
        cv = tk.Canvas(card, bg=T['panel'], height=48, highlightthickness=0, bd=0)
        cv.pack(fill='x', padx=12, pady=(8, 4))

        def draw_bars(_e=None):
            cv.delete('all')
            w = cv.winfo_width(); h = cv.winfo_height()
            if w < 10:
                return
            totals = [d[1] + d[2] for d in last30]
            top = max(totals) or 1
            n = len(totals)
            slot = w / float(n)
            bw = max(2, int(slot) - 2)
            for i, v in enumerate(totals):
                x = int(i * slot)
                bh = int((v / top) * (h - 10))
                col = T['cyan'] if i < n - 1 else T['green']   # today stands out
                cv.create_rectangle(x, h - bh - 1, x + bw, h - 1,
                                    fill=col if v else T['line'], width=0)
            cv.create_text(2, 4, anchor='nw', text=_human_bytes(top),
                           fill=T['muted'], font=('Segoe UI', 7))
        cv.bind('<Configure>', draw_bars)

        # monthly cap
        caprow = tk.Frame(card, bg=T['panel']); caprow.pack(fill='x', padx=12, pady=(6, 4))
        tk.Label(caprow, text=L.get('usage_cap', 'Monthly limit'), fg=T['muted'],
                 bg=T['panel'], font=('Segoe UI', 9), width=18, anchor='w').pack(side='left')
        cap_val = tk.Label(caprow, text='', fg=T['text'], bg=T['panel'],
                           font=('Segoe UI', 9), width=14, anchor='w')
        cap_val.pack(side='left')
        btn = tk.Label(caprow, text='✏  ' + L.get('usage_cap_set', 'Set limit…'),
                       fg=T['cyan'], bg=T['bg2'], font=('Segoe UI', 9),
                       padx=10, pady=4, cursor='hand2')
        btn.pack(side='left')

        barwrap = tk.Frame(card, bg=T['bg2'], height=8)
        fill = tk.Frame(barwrap, bg=T['green'], height=8)

        def refresh_cap():
            gb = float(self.w.cfg.get('data_cap_gb') or 0)
            used = (m_up + m_dn) / (1024.0 ** 3)
            if gb <= 0:
                cap_val.config(text=L.get('usage_cap_off', 'Off'), fg=T['muted'])
                barwrap.pack_forget()
                return
            pct = min(100.0, used / gb * 100.0)
            colour = T['red'] if pct >= 100 else (T['orange'] if pct >= 80 else T['green'])
            cap_val.config(text=f'{used:.1f} / {gb:g} GB  ({pct:.0f}%)', fg=colour)
            barwrap.pack(fill='x', padx=12, pady=(2, 10))
            fill.config(bg=colour)
            barwrap.update_idletasks()
            fill.place(x=0, y=0, relwidth=pct / 100.0, height=8)

        def set_cap(_e=None):
            if self.w._act_set_data_cap(parent=self._win) is not None:
                refresh_cap()
        btn.bind('<Button-1>', set_cap)
        refresh_cap()

        tk.Label(card, text=L.get('usage_cap_hint', ''), fg=T['muted'], bg=T['panel'],
                 font=('Segoe UI', 8), wraplength=520, justify='left').pack(
                     anchor='w', padx=12, pady=(0, 10))


    # ── Weather tab ──
    def _tab_weather(self):
        T = self.T; L = self.L
        self._section('⛅  ' + L.get('weather_lbl', 'Weather'))
        body = tk.Frame(self._content, bg=T['bg']); body.pack(fill='both', expand=True)
        self._check_row(body, L.get('weather_lbl', 'Weather'), 'show_weather',
                        on_toggle=lambda v: (self.w._rebuild(),
                                              self.w._ensure_weather_thread() if v else None))
        tk.Frame(body, bg=T['line'], height=1).pack(fill='x', padx=24, pady=(8, 4))
        self._weather_settings(body)


    # ── About tab ──
    # ── System Info tab ──
    def _set_sys_view(self, mode):
        """Switch the System tab between the Summary and Advanced views. The
        hardware scan is cached (self._sysinfo), so switching is instant."""
        if self.w.cfg.get('sys_view') == mode:
            return
        self.w._set('sys_view', mode)
        self.show_tab('system')

    def _tab_system(self):
        T = self.T; L = self.L
        # Header + Summary/Advanced view toggle
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 6))
        _big_icon(f, '🏠', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L['system'], fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        cur_view = self.w.cfg.get('sys_view', 'summary')
        vt = tk.Frame(f, bg=T['bg']); vt.pack(side='right')
        for mode, lbl in (('summary',  L.get('sys_summary', 'Summary')),
                          ('advanced', L.get('sys_advanced', 'Advanced'))):
            sel = (mode == cur_view)
            b = tk.Label(vt, text=lbl, cursor='hand2', padx=12, pady=3,
                         font=('Segoe UI', 9, 'bold' if sel else 'normal'),
                         bg=(T['cyan'] if sel else T['panel']),
                         fg=('#0d1117' if sel else T['muted']))
            b.pack(side='left', padx=1)
            b.bind('<Button-1>', lambda e, m=mode: self._set_sys_view(m))
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24)
        # Reuse the cached scan when we already have it (e.g. toggling the view)
        cached = getattr(self, '_sysinfo', None)
        if cached is not None:
            self._render_system(cached, None)
            return
        loading = tk.Frame(self._content, bg=T['bg'])
        loading.pack(anchor='w', padx=24, pady=18)
        _hg = _big_icon(loading, '⏳', T['bg'], size=18)
        _hg.pack(side='left', padx=(0, 6))
        tk.Label(loading, text=self.L['loading_sys'],
                 fg=T['cyan'], bg=T['bg'],
                 font=('Segoe UI', 11)).pack(side='left')
        # animate the hourglass while WMI runs
        _frames = ['⏳', '⌛']
        _i = [0]
        def _tick():
            try:
                if loading.winfo_exists():
                    _i[0] = (_i[0] + 1) % 2
                    _img = _emoji_photo(loading, _frames[_i[0]], 36)
                    if _img is not None:
                        _hg.config(image=_img); _hg.image = _img
                    self._win.after(500, _tick)
            except Exception as _swallowed: _note('CustomizeWindow._tab_system._tick', _swallowed)
        self._win.after(500, _tick)
        # Collect in a thread so the UI stays responsive (WMI calls take ~1s);
        # the result comes back through _ui_pump, never a Tk call from _bg
        inbox = queue.SimpleQueue()
        def _bg():
            info = collect_system_info()
            def _show():
                self._sysinfo = info      # cache for instant view switching
                self._render_system(info, loading)
            inbox.put(_show)
        t = threading.Thread(target=_bg, daemon=True)
        t.start()
        _ui_pump(self._win, inbox, t.is_alive)

    def _draw_brand_badge(self, label, pill, fg, style):
        """Draw one clean brand badge as a PhotoImage (height 30px).

        Supersampled 3x with Pillow; transparent background unless the
        brand style is a pill. No external logo files."""
        from PIL import Image, ImageDraw, ImageFont, ImageTk
        SS = 3
        H = 30 * SS

        def _font(size, italic=False, black=False):
            names = (('ariblk.ttf', 'arialbd.ttf') if black else
                     ('segoeuii.ttf', 'ariali.ttf') if italic else
                     ('segoeuib.ttf', 'arialbd.ttf'))
            for fn in names:
                p = os.path.join(r'C:\Windows\Fonts', fn)
                if os.path.exists(p):
                    try:
                        return ImageFont.truetype(p, size)
                    except Exception:
                        pass
            return ImageFont.load_default()

        def _hex(c):
            c = c.lstrip('#')
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (255,)

        italic = style in ('italic',)
        fsize = 17 * SS
        font = _font(fsize, italic=italic,
                     black=style in ('amd', 'aoc', 'msi', 'asus'))
        probe = ImageDraw.Draw(Image.new('RGBA', (4, 4)))
        bb = probe.textbbox((0, 0), label, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        # extra room for brand marks drawn beside the wordmark
        mark_w = {'amd': 34, 'nvidia': 34, 'lg': 34, 'dell': 0,
                  'hp': 0, 'microsoft': 34, 'windows': 34,
                  'corsair': 26, 'viewsonic': 26}.get(style, 0) * SS
        pad = 12 * SS if pill else 4 * SS
        W = int(tw + mark_w + pad * 2)
        W = max(W, 44 * SS)
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if pill:
            d.rounded_rectangle((1 * SS, 3 * SS, W - 1 * SS, H - 3 * SS),
                                radius=8 * SS, fill=_hex(pill))
        x = pad
        cy = H // 2
        if style == 'microsoft':
            cols = ['#f25022', '#7fba00', '#00a4ef', '#ffb900']
            q = 9 * SS
            for i, c in enumerate(cols):
                qx = x + (i % 2) * (q + 2 * SS)
                qy = cy - q - 1 * SS + (i // 2) * (q + 2 * SS)
                d.rectangle((qx, qy, qx + q, qy + q), fill=_hex(c))
            x += mark_w
        elif style == 'windows':
            for i in range(4):
                qx = x + (i % 2) * 11 * SS
                qy = cy - 10 * SS + (i // 2) * 11 * SS
                d.polygon([(qx, qy + 2 * SS), (qx + 9 * SS, qy),
                           (qx + 9 * SS, qy + 9 * SS),
                           (qx, qy + 9 * SS)], fill=_hex('#00adef'))
            x += mark_w
        elif style == 'nvidia':
            # simplified eye/spiral in NVIDIA green
            r = 12 * SS
            d.ellipse((x, cy - r, x + 2 * r, cy + r),
                      outline=_hex('#76b900'), width=3 * SS)
            d.arc((x + 4 * SS, cy - 8 * SS, x + 20 * SS, cy + 8 * SS),
                  start=300, end=140, fill=_hex('#76b900'), width=3 * SS)
            d.ellipse((x + 9 * SS, cy - 3 * SS, x + 15 * SS, cy + 3 * SS),
                      fill=_hex('#76b900'))
            x += mark_w
        elif style == 'lg':
            r = 13 * SS
            d.ellipse((x, cy - r, x + 2 * r, cy + r), fill=_hex('#a50034'))
            d.ellipse((x + 7 * SS, cy - 6 * SS, x + 11 * SS, cy - 2 * SS),
                      fill=(255, 255, 255, 255))
            d.arc((x + 5 * SS, cy - 8 * SS, x + 21 * SS, cy + 8 * SS),
                  start=40, end=320, fill=(255, 255, 255, 255),
                  width=2 * SS)
            x += mark_w
        elif style == 'corsair':
            d.polygon([(x + 2 * SS, cy + 11 * SS), (x + 12 * SS, cy - 12 * SS),
                       (x + 12 * SS, cy + 11 * SS)], fill=_hex('#ffd23f'))
            d.polygon([(x + 14 * SS, cy + 11 * SS),
                       (x + 14 * SS, cy - 6 * SS),
                       (x + 22 * SS, cy + 11 * SS)], fill=_hex('#ffd23f'))
            x += mark_w
        elif style == 'viewsonic':
            for i, c in enumerate(('#e30613', '#f39200', '#009640')):
                bx = x + i * 7 * SS
                d.polygon([(bx, cy + 8 * SS), (bx + 5 * SS, cy - 9 * SS),
                           (bx + 10 * SS, cy + 8 * SS)], fill=_hex(c))
            x += mark_w
        # wordmark (skewed for italic styles like MSI/ASUS)
        tx = x - bb[0]
        ty = cy - th // 2 - bb[1]
        if italic:
            layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text((tx, ty), label, font=font,
                                       fill=_hex(fg))
            layer = layer.transform(
                (W, H), Image.AFFINE, (1, -0.22, 0.22 * cy, 0, 1, 0),
                resample=Image.BICUBIC)
            img.alpha_composite(layer)
            d = ImageDraw.Draw(img)
        else:
            d.text((tx, ty), label, font=font, fill=_hex(fg))
        if style == 'amd':
            # characteristic square arrow after the wordmark
            ax = x + tw + 8 * SS
            ay = cy - 11 * SS
            d.rectangle((ax, ay, ax + 22 * SS, ay + 22 * SS),
                        outline=(255, 255, 255, 255), width=3 * SS)
            d.polygon([(ax + 5 * SS, ay + 17 * SS),
                       (ax + 17 * SS, ay + 5 * SS),
                       (ax + 17 * SS, ay + 17 * SS)],
                      fill=(255, 255, 255, 255))
        elif style == 'intel':
            d.arc((x - 2 * SS, cy - 15 * SS, x + tw + 4 * SS,
                   cy + 15 * SS), start=200, end=340,
                  fill=_hex('#00a3e0'), width=3 * SS)
            d.ellipse((x + tw - 2 * SS, cy - 16 * SS, x + tw + 3 * SS,
                       cy - 11 * SS), fill=_hex('#00a3e0'))
        elif style == 'dell':
            r = 14 * SS
            cx = W // 2
            d.ellipse((cx - r - 16 * SS, cy - r, cx + r + 16 * SS, cy + r),
                      outline=_hex('#38bdf8'), width=3 * SS)
        elif style == 'hp':
            r = 14 * SS
            cx = W // 2
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_hex('#0096d6'))
            d.text((cx - tw // 2 - bb[0], ty), label, font=font,
                   fill=(255, 255, 255, 255))
        elif style == 'asrock':
            d.rectangle((x, cy + 12 * SS, x + tw, cy + 15 * SS),
                        fill=_hex('#00a3e0'))
        elif style == 'kioxia':
            d.rectangle((x, cy + 12 * SS, x + tw, cy + 15 * SS),
                        fill=_hex('#e60012'))
        img = img.resize((max(1, W // SS), 30), Image.LANCZOS)
        return ImageTk.PhotoImage(img, master=self._win)

    def _render_system(self, info, loading_lbl):
        # The hardware scan runs in a background thread; by the time it calls
        # back the user may have switched tabs. If System is no longer the
        # active tab, drop the result — otherwise we'd paint the System widgets
        # into whatever tab is now showing (e.g. Tools) and break the layout.
        if self._active_tab != 'system':
            return
        try: loading_lbl.destroy()
        except Exception as _swallowed: _note('CustomizeWindow._render_system', _swallowed)
        T = self.T
        # Scrollable body
        # value labels that should re-wrap when the window is resized (so long
        # values like the CPU model or BIOS string wrap instead of being clipped)
        sys_vals = []
        def _rewrap(e):
            # leave room for the key column (~150 px) + paddings + scrollbar
            wl = max(140, e.width - 210)
            for vl in sys_vals:
                try: vl.configure(wraplength=wl)
                except Exception as _swallowed: _note('CustomizeWindow._render_system._rewrap', _swallowed)
        canvas, body = self._scroll_area(on_resize=_rewrap)

        def _brand_logo(parent, name, bg_color):
            """Clean drawn brand badge (Pillow, supersampled, cached).

            No external logo files: each badge is drawn in the brand's
            colours/style (MSI red italic, AMD arrow, AOC red pill,
            NVIDIA eye, Intel blue, Dell/HP/LG circles, Microsoft
            squares...). Unknown brands get a neutral pill with the
            name. Returns a Label, or None on failure."""
            n = (name or '').lower()
            BRANDS = (
                (('nvidia', 'geforce', 'rtx', 'gtx', 'quadro'),   'nvidia'),
                (('radeon', 'ryzen', 'amd', 'authenticamd',
                  'epyc', 'threadripper'),                         'amd'),
                (('intel', 'genuineintel', 'core(tm)', 'celeron',
                  'pentium', 'xeon', 'arc '),                      'intel'),
                (('asustek', 'asus', 'rog '),                      'asus'),
                (('micro-star', 'msi'),                            'msi'),
                (('gigabyte', 'aorus'),                            'gigabyte'),
                (('asrock',),                                      'asrock'),
                (('biostar',),                                     'biostar'),
                (('supermicro',),                                  'supermicro'),
                (('evga',),                                        'evga'),
                (('zotac',),                                       'zotac'),
                (('sapphire',),                                    'sapphire'),
                (('powercolor',),                                  'powercolor'),
                (('xfx',),                                         'xfx'),
                (('samsung',),                                     'samsung'),
                (('lg ', 'lg electronics', 'lg display', 'goldstar'),'lg'),
                (('dell',),                                        'dell'),
                (('hewlett', 'hp '),                               'hp'),
                (('lenovo',),                                      'lenovo'),
                (('acer',),                                        'acer'),
                (('benq',),                                        'benq'),
                (('aoc',),                                         'aoc'),
                (('philips',),                                     'philips'),
                (('viewsonic',),                                   'viewsonic'),
                (('iiyama',),                                      'iiyama'),
                (('xiaomi', 'xmi'),                                'xiaomi'),
                (('razer',),                                       'razer'),
                (('corsair',),                                     'corsair'),
                (('kingston', 'hyperx', 'fury'),                   'kingston'),
                (('g.skill', 'gskill', 'g skill'),                 'gskill'),
                (('crucial', 'micron'),                            'crucial'),
                (('teamgroup', 'team group'),                      'teamgroup'),
                (('adata', 'xpg'),                                 'adata'),
                (('western digital', 'wdc', ' wd '),               'wd'),
                (('seagate',),                                     'seagate'),
                (('sandisk',),                                     'sandisk'),
                (('toshiba', 'kioxia'),                            'kioxia'),
                (('lexar',),                                       'lexar'),
                (('realtek',),                                     'realtek'),
                (('creative',),                                    'creative'),
                (('logitech',),                                    'logitech'),
                (('microsoft',),                                   'microsoft'),
                (('windows',),                                     'windows'),
            )
            key = None
            for keys, k in BRANDS:
                if any(kw in n for kw in keys):
                    key = k; break
            # label, pill bg (None = transparent), text colour, style
            SPEC = {
                'msi': ('msi', None, '#ff1e2d', 'italic'),
                'amd': ('AMD', None, '#ffffff', 'amd'),
                'aoc': ('AOC', '#e60012', '#ffffff', 'pill'),
                'nvidia': ('NVIDIA', None, '#ffffff', 'nvidia'),
                'intel': ('intel', None, '#00a3e0', 'intel'),
                'asus': ('ASUS', None, '#ffffff', 'italic'),
                'gigabyte': ('GIGABYTE', None, '#ff7a1a', 'plain'),
                'asrock': ('ASRock', None, '#ffffff', 'asrock'),
                'biostar': ('BIOSTAR', None, '#7ac74f', 'plain'),
                'supermicro': ('Supermicro', '#003da5', '#ffffff', 'pill'),
                'evga': ('EVGA', None, '#ffffff', 'plain'),
                'zotac': ('ZOTAC', None, '#ffd200', 'plain'),
                'sapphire': ('SAPPHIRE', None, '#7dd3fc', 'plain'),
                'powercolor': ('PowerColor', None, '#ff4d4d', 'plain'),
                'xfx': ('XFX', None, '#ffffff', 'italic'),
                'samsung': ('SAMSUNG', '#1428a0', '#ffffff', 'pill'),
                'lg': ('LG', None, '#ffffff', 'lg'),
                'dell': ('DELL', None, '#38bdf8', 'dell'),
                'hp': ('hp', None, '#ffffff', 'hp'),
                'lenovo': ('Lenovo', '#e2231a', '#ffffff', 'pill'),
                'acer': ('acer', None, '#83b81a', 'plain'),
                'benq': ('BenQ', '#80278d', '#ffffff', 'pill'),
                'philips': ('PHILIPS', None, '#4da3ff', 'plain'),
                'viewsonic': ('ViewSonic', None, '#ffffff', 'viewsonic'),
                'iiyama': ('iiyama', '#003366', '#ffffff', 'pill'),
                'xiaomi': ('MI', '#ff6700', '#ffffff', 'pill'),
                'razer': ('RAZER', None, '#44d62c', 'plain'),
                'corsair': ('CORSAIR', None, '#ffd23f', 'corsair'),
                'kingston': ('Kingston', '#c8102e', '#ffffff', 'pill'),
                'gskill': ('G.SKILL', None, '#ff2e3e', 'italic'),
                'crucial': ('Crucial', '#005baa', '#ffffff', 'pill'),
                'teamgroup': ('TEAMGROUP', None, '#ffffff', 'plain'),
                'adata': ('ADATA', None, '#ff2e3e', 'italic'),
                'wd': ('WD', '#0057b8', '#ffffff', 'pill'),
                'seagate': ('SEAGATE', None, '#7fb800', 'plain'),
                'sandisk': ('SanDisk', None, '#ff2e3e', 'plain'),
                'kioxia': ('KIOXIA', None, '#ffffff', 'kioxia'),
                'lexar': ('Lexar', None, '#ffffff', 'plain'),
                'realtek': ('Realtek', None, '#7dd3fc', 'plain'),
                'creative': ('Creative', '#e2231a', '#ffffff', 'pill'),
                'logitech': ('logitech', None, '#00e6c3', 'plain'),
                'microsoft': ('Microsoft', None, '#ffffff', 'microsoft'),
                'windows': ('Windows', None, '#38bdf8', 'windows'),
            }
            if key in SPEC:
                label, pill, fg, style = SPEC[key]
                cache_key = key
            else:
                # unknown brand: neutral pill with the first clean word
                word = ''
                for tok in re.split(r'[^A-Za-z]+', name or ''):
                    if len(tok) >= 3 and tok.lower() not in (
                            'unknown', 'standard', 'generic', 'the',
                            'to', 'be', 'filled', 'oem'):
                        word = tok; break
                if not word:
                    return None
                label, pill, fg, style = word[:14], '#2b3d5c', '#ffffff', 'pill'
                cache_key = 'unknown:' + label.lower()
            cache = getattr(self, '_brand_logo_cache', None)
            if cache is None:
                cache = {}
                self._brand_logo_cache = cache
            if cache_key not in cache:
                try:
                    cache[cache_key] = self._draw_brand_badge(
                        label, pill, fg, style)
                except Exception as _swallowed:
                    _note('CustomizeWindow._render_system._brand_logo',
                          _swallowed)
                    return None
            img = cache[cache_key]
            if img is None:
                return None
            lbl = tk.Label(parent, image=img, bg=bg_color, bd=0,
                           width=img.width(), height=img.height())
            lbl.image = img
            return lbl

        def section(title, icon, color, badge_src=None):
            sf = tk.Frame(body, bg=T['panel'], bd=0, highlightthickness=0)
            sf.pack(fill='x', pady=(4, 2))
            hdr = tk.Frame(sf, bg=T['panel']); hdr.pack(fill='x', padx=12, pady=(4, 2))
            _big_icon(hdr, icon, T['panel'], size=18).pack(side='left', padx=(0, 4))
            tk.Label(hdr, text=title, fg=color, bg=T['panel'],
                     font=('Segoe UI', 12, 'bold')).pack(side='left')
            # brand logo on the right
            logo = _brand_logo(hdr, badge_src, T['panel']) if badge_src else None
            if logo is not None:
                logo.pack(side='right', padx=(0, 4))
            return sf

        def kv(parent, k, v, value_color=None):
            if v in (None, ''): return
            r = tk.Frame(parent, bg=T['panel']); r.pack(fill='x', padx=18, pady=2)
            tk.Label(r, text=k, fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 9), width=20, anchor='nw').pack(
                         side='left', anchor='n')
            vl = tk.Label(r, text=str(v), fg=(value_color or T['text']),
                          bg=T['panel'], font=('Segoe UI', 9), anchor='w',
                          justify='left', wraplength=480)
            vl.pack(side='left', fill='x', expand=True)
            sys_vals.append(vl)

        # ── Performance / live bottleneck (v2.8) ──
        L = self.L
        s = section(L.get('sys_perf', 'Performance (live)'), '📈', T['cyan'])
        bn_row = tk.Frame(s, bg=T['panel']); bn_row.pack(fill='x', padx=18, pady=2)
        tk.Label(bn_row, text=L.get('bn_label', 'Limiting factor'),
                 fg=T['muted'], bg=T['panel'], font=('Segoe UI', 9),
                 width=20, anchor='w').pack(side='left')
        bn_val = tk.Label(bn_row, text='…', fg=T['text'], bg=T['panel'],
                          font=('Segoe UI', 9, 'bold'), anchor='w')
        bn_val.pack(side='left')
        bn_metrics = tk.Label(s, text='', fg=T['muted'], bg=T['panel'],
                              font=('Segoe UI', 8), anchor='w')
        bn_metrics.pack(fill='x', padx=18, pady=(0, 2))
        # uptime (live) + boot time (static)
        import datetime as _dt
        try:
            _boot_str = _dt.datetime.fromtimestamp(
                psutil.boot_time()).strftime('%d/%m/%Y  %H:%M')
        except Exception:
            _boot_str = '—'
        up_row = tk.Frame(s, bg=T['panel']); up_row.pack(fill='x', padx=18, pady=2)
        tk.Label(up_row, text=L.get('sys_uptime', 'Uptime'), fg=T['muted'],
                 bg=T['panel'], font=('Segoe UI', 9), width=20, anchor='w').pack(side='left')
        up_val = tk.Label(up_row, text=_uptime_str(), fg=T['green'], bg=T['panel'],
                          font=('Segoe UI', 9), anchor='w')
        up_val.pack(side='left')
        bt_row = tk.Frame(s, bg=T['panel']); bt_row.pack(fill='x', padx=18, pady=2)
        tk.Label(bt_row, text=L.get('sys_booted', 'Booted'), fg=T['muted'],
                 bg=T['panel'], font=('Segoe UI', 9), width=20, anchor='w').pack(side='left')
        tk.Label(bt_row, text=_boot_str, fg=T['text'], bg=T['panel'],
                 font=('Segoe UI', 9), anchor='w').pack(side='left')
        tk.Frame(s, bg=T['panel'], height=8).pack()

        # rolling smoothing buffers (~4 s) + per-disk busy-time tracker
        from collections import deque as _dq
        _buf = {k: _dq(maxlen=4) for k in ('cpu', 'gpu', 'ram', 'vram', 'disk')}
        _disk_prev = {}   # disk name -> (busy_time_ms, wall_time_s)
        _VERDICT = {
            'idle':     (L.get('bn_idle', 'Idle — system not under load'), T['green']),
            'balanced': (L.get('bn_none', 'Balanced — all components have headroom'), T['green']),
            'cpu':  (L.get('bn_cpu',  'CPU-bound'),        T['orange']),
            'gpu':  (L.get('bn_gpu',  'GPU-bound'),        T['orange']),
            'disk': (L.get('bn_disk', 'Disk-bound (I/O)'), T['orange']),
            'ram':  (L.get('bn_ram',  'RAM near full'),    T['red']),
            'vram': (L.get('bn_vram', 'VRAM near full'),   T['red']),
        }

        def _avg(dq):
            vals = [v for v in dq if v is not None]
            return (sum(vals) / len(vals)) if vals else None

        def _refresh_bn():
            try:
                if not bn_val.winfo_exists():
                    return   # tab switched or window closed → stop the loop
            except Exception as _swallowed:
                _note('CustomizeWindow._render_system._refresh_bn', _swallowed)
                return
            w = self.w
            per = list(getattr(w, '_percpu', []) or [])
            cpu_now = (sum(per) / len(per)) if per else None
            gpu_now = getattr(w, '_gpu', None)
            vram_now = None
            gm = getattr(w, '_gpu_mem', None); vt = getattr(w, '_vram_total', None)
            if gm is not None and vt:
                vram_now = gm / vt * 100.0
            try:    ram_now = psutil.virtual_memory().percent
            except Exception: ram_now = None
            # disk active-time %: max busy ratio across physical disks
            disk_now = None
            try:
                now = time.time()
                for name, d in psutil.disk_io_counters(perdisk=True).items():
                    bt = getattr(d, 'busy_time', None)
                    if bt is None:
                        continue
                    prev = _disk_prev.get(name)
                    if prev is not None and now > prev[1]:
                        act = (bt - prev[0]) / ((now - prev[1]) * 1000.0) * 100.0
                        act = max(0.0, min(100.0, act))
                        disk_now = act if disk_now is None else max(disk_now, act)
                    _disk_prev[name] = (bt, now)
            except Exception as _swallowed:
                _note('CustomizeWindow._render_system._refresh_bn', _swallowed)
            for k, v in (('cpu', cpu_now), ('gpu', gpu_now), ('ram', ram_now),
                         ('vram', vram_now), ('disk', disk_now)):
                _buf[k].append(v)
            res = analyze_bottleneck(_avg(_buf['cpu']), per, _avg(_buf['gpu']),
                                     _avg(_buf['ram']), _avg(_buf['vram']),
                                     _avg(_buf['disk']))
            label, color = _VERDICT.get(res['key'], (res['key'], T['text']))
            if res.get('load') is not None and res['key'] in (
                    'cpu', 'gpu', 'ram', 'vram', 'disk'):
                label = f"{label}  ({res['load']:.0f}%)"
            try:
                bn_val.config(text=label, fg=color)
                bn_metrics.config(text=res.get('metrics', ''))
                up_val.config(text=_uptime_str())
                self._win.after(1000, _refresh_bn)
            except Exception as _swallowed:
                _note('CustomizeWindow._render_system._refresh_bn', _swallowed)

        _refresh_bn()

        def _footer():
            # ── Copy-all button ──
            _copy_lbl = '📋  ' + self.L['copy_all']
            def _copy_all():
                try:
                    txt = self._format_sysinfo_text(info)
                    self._win.clipboard_clear()
                    self._win.clipboard_append(txt)
                    cp_btn.config(text='✓  ' + self.L['copied'])
                    self._win.after(1500, lambda: cp_btn.config(text=_copy_lbl))
                except Exception as _swallowed: _note('CustomizeWindow._render_system._footer._copy_all', _swallowed)
            cp_btn = tk.Label(body, text=_copy_lbl, fg=T['cyan'], bg=T['bg'],
                              font=('Segoe UI', 10), padx=12, pady=6, cursor='hand2')
            cp_btn.pack(anchor='w', padx=4, pady=8)
            cp_btn.bind('<Button-1>', lambda e: _copy_all())
            # ── Diagnostics: hardware self-test ──
            _diag_lbl = '🩺  ' + self.L.get('run_diag', 'Run diagnostics')
            def _run_diag():
                try:
                    rows = run_diagnostics()
                    txt = format_diagnostics(rows)
                    self._win.clipboard_clear(); self._win.clipboard_append(txt)
                    fails = sum(1 for _, s, _ in rows if s != 'OK')
                    msg = self.L.get('diag_done', '{ok}/{n} OK · copied to clipboard').format(
                        ok=len(rows) - fails, n=len(rows))
                    diag_btn.config(text='✓  ' + msg)
                    self._win.after(3500, lambda: diag_btn.config(text=_diag_lbl))
                except Exception:
                    diag_btn.config(text='⚠  ' + self.L.get('diag_fail', 'Diagnostics failed'))
            diag_btn = tk.Label(body, text=_diag_lbl, fg=T['cyan'], bg=T['bg'],
                                font=('Segoe UI', 10), padx=12, pady=6, cursor='hand2')
            diag_btn.pack(anchor='w', padx=4, pady=(0, 8))
            diag_btn.bind('<Button-1>', lambda e: _run_diag())
            tk.Label(body, text='   ' + self.L.get('diag_hint',
                     'Paste this in a bug report so we can help.'),
                     fg=T['muted'], bg=T['bg'], font=('Segoe UI', 8),
                     anchor='w').pack(anchor='w', padx=4, pady=(0, 10))

        # ── View branch: Summary (Speccy-like) vs Advanced (full detail) ──
        if self.w.cfg.get('sys_view', 'summary') == 'summary':
            self._render_sys_summary(body, info, section, kv, sys_vals)
            _footer()
            return

        # ── Machine (make / model) ──
        mach = info.get('machine', {})
        if mach.get('model') or mach.get('manufacturer'):
            badge = (mach.get('manufacturer', '') + ' ' +
                     mach.get('model', '')).strip()
            s = section(L.get('sys_machine', 'System'), '🏠', T['blue'],
                        badge_src=badge)
            if mach.get('manufacturer'): kv(s, 'Manufacturer', mach['manufacturer'])
            if mach.get('model'):        kv(s, 'Model', mach['model'])
            if mach.get('family') and mach['family'] != mach.get('model'):
                kv(s, 'Family', mach['family'])
            form = ' '.join(x for x in (mach.get('form', ''),
                                        mach.get('type', '')) if x)
            if form: kv(s, 'Type', form)
            if mach.get('name'): kv(s, 'Device name', mach['name'])
            if mach.get('user'): kv(s, 'Signed in', mach['user'])
            if mach.get('domain'):      kv(s, 'Domain', mach['domain'])
            elif mach.get('workgroup'): kv(s, 'Workgroup', mach['workgroup'])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── CPU ──
        cpu = info.get('cpu', {})
        s = section('CPU', '💻', T['cyan'], badge_src=cpu.get('name', ''))
        if cpu.get('name'): kv(s, 'Model', cpu['name'])
        if cpu.get('manufacturer'): kv(s, 'Vendor', cpu['manufacturer'])
        if cpu.get('cores'):
            kv(s, 'Cores / Threads',
               f"{cpu['cores']} / {cpu.get('threads', cpu['cores'])}")
        if cpu.get('base_mhz'):
            base_ghz = cpu['base_mhz'] / 1000
            cur = cpu.get('current_mhz')
            kv(s, 'Clock',
               f"{cpu.get('current_mhz', cpu['base_mhz'])/1000:.2f} GHz / base {base_ghz:.2f} GHz")
        if cpu.get('l2_kb'):
            kv(s, 'L2 cache', f"{cpu['l2_kb']/1024:.0f} MB")
        if cpu.get('l3_kb'):
            kv(s, 'L3 cache', f"{cpu['l3_kb']/1024:.0f} MB")
        if cpu.get('socket'):
            kv(s, 'Socket', cpu['socket'])
        if cpu.get('virt') is not None:
            kv(s, 'Virtualization', 'Enabled' if cpu['virt'] else 'Disabled',
               T['green'] if cpu['virt'] else T['muted'])
        tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── RAM ──
        ram = info.get('ram', {})
        s = section('RAM', '📏', T['green'])
        if ram.get('total'):
            kv(s, 'Total', _human_bytes(ram['total'])
               + (f"  ·  {ram['type']}" if ram.get('type') else ''))
            kv(s, 'In use', f"{_human_bytes(ram['used'])}  ({ram['percent']:.0f}%)",
               T['orange'])
            kv(s, 'Free', _human_bytes(ram['free']), T['green'])
        if ram.get('swap_total'):
            kv(s, 'Page file',
               f"{_human_bytes(ram['swap_used'])} / {_human_bytes(ram['swap_total'])}")
        if ram.get('slots'):
            used = len([m for m in ram.get('modules', []) if m.get('capacity')])
            sl = f"{used} / {ram['slots']} used"
            if ram.get('max_bytes'): sl += f"  ·  max {_human_bytes(ram['max_bytes'])}"
            kv(s, 'Slots', sl)
        for i, m in enumerate(ram.get('modules', [])[:8]):
            cap = _human_bytes(m['capacity']) if m['capacity'] else '?'
            spd = f"{m['speed']} MHz" if m.get('speed') else ''
            mfr = (m.get('mfr') or '').strip()
            slot = (m.get('slot') or '').strip()
            details = ' · '.join(x for x in (cap, spd, mfr) if x)
            kv(s, slot or f'Module {i+1}', details)
        tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── GPU ──
        gpus = info.get('gpu', [])
        if gpus:
            s = section('GPU', 'GPU_CARD', T['magenta'],
                        badge_src=gpus[0].get('name', ''))
            for g in gpus:
                kv(s, 'Model', g.get('name', '?'))
                if g.get('vendor'):    kv(s, 'Vendor', g['vendor'])
                if g.get('processor') and g['processor'] != g.get('name'):
                    kv(s, 'Processor', g['processor'])
                if g.get('vram'):
                    kv(s, 'VRAM', _human_bytes(g['vram']))
                if g.get('driver'):
                    kv(s, 'Driver', g['driver'])
                if g.get('driver_date'):
                    kv(s, 'Driver date', g['driver_date'])
                if g.get('res') and g['res'][0]:
                    res = f"{g['res'][0]} × {g['res'][1]}"
                    if g.get('hz'): res += f"  @ {g['hz']} Hz"
                    if g.get('bpp'): res += f"  ·  {g['bpp']}-bit"
                    kv(s, 'Resolution', res)
                tk.Frame(s, bg=T['panel'], height=6).pack()
            # live usage + VRAM in use (from the widget's own GPU counters)
            gu = getattr(self.w, '_gpu', None)
            if gu is not None:
                kv(s, 'Usage (live)', f"{gu:.0f}%",
                   T['orange'] if gu >= 80 else T['green'])
            gm = getattr(self.w, '_gpu_mem', None)
            vt = getattr(self.w, '_vram_total', None)
            if gm is not None and vt:
                kv(s, 'VRAM in use',
                   f"{gm:.1f} / {vt:.1f} GB  ({gm/vt*100:.0f}%)")
            _slow = getattr(self.w, '_slow', None)
            # asks the poller to load the .NET reader on first need
            try: _slow.request_gpu_temp()
            except Exception as _swallowed: _note('CustomizeWindow._render_system', _swallowed)
            gt = getattr(_slow, 'nvidia_temp_c', None)
            if gt is None:
                gt = getattr(_slow, 'lhm_gpu_temp_c', None)
            if gt is not None:
                kv(s, 'Temperature', f"{gt:.0f}°C",
                   T['red'] if gt >= 85 else (T['orange'] if gt >= 70 else T['green']))
            tk.Frame(s, bg=T['panel'], height=2).pack()

        # ── Motherboard ──
        mb = info.get('mobo', {})
        if mb.get('product') or mb.get('manufacturer'):
            badge = mb.get('manufacturer','') + ' ' + mb.get('product','')
            s = section(self.L['sys_mobo'], 'MOBO_CARD', T['orange'], badge_src=badge)
            if mb.get('manufacturer'): kv(s, 'Vendor', mb['manufacturer'])
            if mb.get('product'):      kv(s, 'Model',  mb['product'])
            if mb.get('version'):      kv(s, 'Version', mb['version'])
            bios = info.get('bios', {})
            if bios.get('version'):
                bv = bios['version']
                if bios.get('date'): bv += '  ·  ' + bios['date']
                kv(s, 'BIOS', bv)
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Monitors ──
        mons = info.get('monitors', [])
        if mons:
            for i, m in enumerate(mons):
                title = self.L['sys_monitor'] + ('' if len(mons) == 1 else f' {i+1}')
                badge = (m.get('manufacturer','') + ' ' + m.get('model','')).strip()
                s = section(title, '📺', T['cyan'], badge_src=badge)
                if m.get('manufacturer'): kv(s, 'Vendor', m['manufacturer'])
                if m.get('model'):        kv(s, 'Model',  m['model'])
                if m.get('code'):         kv(s, 'Code',   m['code'])
                if m.get('year'):         kv(s, 'Year',   m['year'])
                tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Audio ──
        audios = info.get('audio', [])
        if audios:
            s = section(self.L['sys_audio'], '🎧', T['magenta'],
                        badge_src=audios[0].get('manufacturer','') + ' ' + audios[0].get('name',''))
            for a in audios:
                kv(s, a.get('manufacturer', '') or 'Device', a['name'][:60])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Optical drives ──
        opts = info.get('optical', [])
        if opts:
            s = section(self.L['sys_optical'], '📀', T['orange'])
            for o in opts:
                lbl = o.get('drive', '') or o.get('manufacturer', '') or 'Drive'
                kv(s, lbl, o['name'][:60])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── OS ──
        os_ = info.get('os', {})
        s = section('Windows', '🪟', T['blue'])
        if os_.get('name'): kv(s, 'Edition', os_['name'])
        if os_.get('version'):
            v = os_['version']
            if os_.get('build'): v += f"  (build {os_['build']})"
            kv(s, 'Version', v)
        if os_.get('arch'): kv(s, 'Architecture', os_['arch'])
        if os_.get('installed'): kv(s, 'Installed', os_['installed'])
        if os_.get('activated') is not None:
            kv(s, 'Activation', 'Activated' if os_['activated'] else 'Not activated',
               T['green'] if os_['activated'] else T['orange'])
        # (uptime now lives in the live "Performance" section above)
        tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Security (Secure Boot + TPM) ──
        sec = info.get('security', {})
        if sec:
            s = section(L.get('sys_security', 'Security'), '🔐', T['green'])
            sb = sec.get('secure_boot')
            if sb is not None:
                kv(s, 'Secure Boot', 'On' if sb else 'Off',
                   T['green'] if sb else T['orange'])
            if sec.get('firmware'): kv(s, 'Firmware', sec['firmware'])
            if sec.get('tpm_present'):
                v = 'TPM ' + (sec.get('tpm_version') or '?')
                if not sec.get('tpm_enabled'): v += '  (disabled)'
                kv(s, 'TPM', v,
                   T['green'] if sec.get('tpm_enabled') else T['orange'])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Physical drives (SSD/HDD hardware) ──
        drives = info.get('drives', [])
        if drives:
            s = section(L.get('sys_drives', 'Drives'), '💾', T['orange'],
                        badge_src=drives[0].get('model', ''))
            for d in drives:
                bits = []
                if d.get('size'): bits.append(_human_bytes(d['size']))
                if d.get('kind'): bits.append(d['kind'])
                if d.get('bus'):  bits.append(d['bus'])
                kv(s, d.get('kind') or 'Drive', d['model'])
                if bits:
                    kv(s, '', '  ·  '.join(bits))
                health = d.get('health') or d.get('status')
                if health:
                    ok = health.lower() in ('ok', 'healthy')
                    kv(s, '', ('✓ ' if ok else '⚠ ') + ('Healthy' if ok else health),
                       T['green'] if ok else T['orange'])
                smart = []
                if d.get('temp') is not None:
                    smart.append(f"{L.get('health_temp','Temperature')} {d['temp']:.0f}°C")
                if d.get('wear') is not None:
                    smart.append(f"{L.get('health_wear','Wear')} {d['wear']:.0f}%")
                if d.get('hours') is not None:
                    smart.append(f"{L.get('health_hours','Powered on')} {d['hours']:,.0f} h")
                if smart:
                    kv(s, '', '  ·  '.join(smart))
            if not any(d.get('temp') is not None for d in drives):
                kv(s, '', L.get('health_admin', ''), T['muted'])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Disks ──
        disks = info.get('disks', [])
        if disks:
            s = section(self.L['sys_storage'], '🗃️', T['orange'])
            for d in disks:
                kv(s, d['device'],
                   f"{_human_bytes(d['used'])} used of {_human_bytes(d['total'])}  "
                   f"({d['percent']:.0f}%)  ·  {d.get('fstype','')}")
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Network ──
        nets = info.get('net', [])
        if nets:
            s = section(self.L['sys_network'], '🌐', T['cyan'])
            for n in nets:
                bits = []
                if n.get('ip'): bits.append(f"IP {n['ip']}")
                if n.get('mac'): bits.append(f"MAC {n['mac']}")
                if n.get('speed_mbps'):
                    bits.append(f"{n['speed_mbps']} Mbps")
                kv(s, n['name'][:30], '  ·  '.join(bits))
            ni = info.get('net_info', {})
            if ni.get('gateway'): kv(s, 'Gateway', ni['gateway'])
            if ni.get('dns'):     kv(s, 'DNS', ', '.join(ni['dns']))
            if ni.get('public_ip'): kv(s, 'Public IP', ni['public_ip'])
            tk.Frame(s, bg=T['panel'], height=8).pack()

        # ── Battery (kept near the bottom) ──
        batt = info.get('battery', {})
        if batt.get('percent') is not None:
            s = section(L.get('sys_battery', 'Battery'), '🔋', T['green'])
            pct = batt['percent']
            pct_col = T['green'] if pct > 40 else (T['orange'] if pct > 15 else T['red'])
            if batt.get('plugged'):
                state = 'Fully charged' if pct >= 99 else 'Charging'
            else:
                state = 'On battery (discharging)'
            if batt.get('left') and not batt.get('plugged'):
                state += f"  ·  {batt['left']} left"
            kv(s, 'Charge', f"{pct}%", pct_col)
            kv(s, 'Status', state)
            if batt.get('health') is not None:
                h = batt['health']
                kv(s, 'Health', f"{h}%  ({'Good' if h >= 80 else 'Fair' if h >= 60 else 'Poor'})",
                   T['green'] if h >= 80 else (T['orange'] if h >= 60 else T['red']))
            if batt.get('full_mwh'):
                cap = f"{batt['full_mwh']/1000:.1f} Wh"
                if batt.get('design_mwh'):
                    cap += f"  (design {batt['design_mwh']/1000:.1f} Wh)"
                kv(s, 'Capacity', cap)
            if batt.get('voltage'):   kv(s, 'Voltage', f"{batt['voltage']} V")
            if batt.get('cycles'):    kv(s, 'Cycles', str(batt['cycles']))
            if batt.get('name'):      kv(s, 'Model', batt['name'])
            if batt.get('chemistry'): kv(s, 'Chemistry', batt['chemistry'])
            tk.Button(s, text='📄  ' + L.get('sys_battreport', 'Battery report'),
                     command=self._open_battery_report,
                     bg=T['panel'], fg=T['text'], bd=0,
                     font=('Segoe UI', 10), padx=14, pady=6,
                     activebackground=T['bg2'], activeforeground=T['cyan'],
                     cursor='hand2').pack(anchor='w', padx=4, pady=(4, 0))
            tk.Frame(s, bg=T['panel'], height=8).pack()

        _footer()

    def _render_sys_summary(self, body, info, section, kv, sys_vals):
        """Compact "at a glance" view (Speccy-style) — the key specs only."""
        T = self.T; L = self.L
        mach = info.get('machine', {}); cpu = info.get('cpu', {})
        ram = info.get('ram', {}); gpus = info.get('gpu', [])
        os_ = info.get('os', {}); sec = info.get('security', {})
        badge = (mach.get('manufacturer', '') + ' ' + mach.get('model', '')).strip()
        s = section(L.get('sys_summary', 'Summary'), '🌟', T['cyan'], badge_src=badge)
        if mach.get('model'):
            mfr = (mach.get('manufacturer', '') + ' ') if mach.get('manufacturer') else ''
            kv(s, L.get('sys_machine', 'System'), mfr + mach['model'])
        if cpu.get('name'):
            extra = ''
            if cpu.get('cores'):
                extra += f"  ·  {cpu['cores']}C / {cpu.get('threads', cpu['cores'])}T"
            if cpu.get('base_mhz'):
                extra += f"  ·  {cpu['base_mhz']/1000:.2f} GHz"
            kv(s, 'CPU', cpu['name'] + extra)
        if ram.get('total'):
            rv = _human_bytes(ram['total'])
            mods = [m for m in ram.get('modules', []) if m.get('capacity')]
            if mods:
                rv += f"  ·  {len(mods)} DIMM"
                if ram.get('type'):      rv += f"  ·  {ram['type']}"
                if mods[0].get('speed'): rv += f"  ·  {mods[0]['speed']} MHz"
            if ram.get('slots'):
                rv += f"  ({len(mods)}/{ram['slots']} slots)"
            kv(s, 'RAM', rv)
        if gpus:
            gv = ', '.join(g.get('name', '') for g in gpus if g.get('name'))
            _slow = getattr(self.w, '_slow', None)
            # asks the poller to load the .NET reader on first need
            try: _slow.request_gpu_temp()
            except Exception as _swallowed: _note('CustomizeWindow._render_sys_summary', _swallowed)
            gt = getattr(_slow, 'nvidia_temp_c', None)
            if gt is None:
                gt = getattr(_slow, 'lhm_gpu_temp_c', None)
            gcol = None
            if gt is not None:
                gv += f"  ·  {gt:.0f}°C"
                gcol = T['red'] if gt >= 85 else (T['orange'] if gt >= 70 else T['green'])
            kv(s, 'GPU', gv, gcol)
        mb = info.get('mobo', {})
        if mb.get('product') or mb.get('manufacturer'):
            kv(s, L.get('sys_mobo', 'Motherboard'),
               (mb.get('manufacturer', '') + ' ' + mb.get('product', '')).strip())
        tot = sum(d.get('size', 0) for d in info.get('drives', [])) \
            or sum(d.get('total', 0) for d in info.get('disks', []))
        if tot:
            kv(s, L.get('sys_storage', 'Storage'), _human_bytes(tot))
        if gpus and gpus[0].get('res') and gpus[0]['res'][0]:
            g0 = gpus[0]
            disp = f"{g0['res'][0]} × {g0['res'][1]}"
            if g0.get('hz'): disp += f"  @ {g0['hz']} Hz"
            kv(s, L.get('sys_monitor', 'Display'), disp)
        if os_.get('name'):
            ov = os_['name']
            if os_.get('build'): ov += f"  (build {os_['build']})"
            if os_.get('activated') is not None:
                ov += '  ·  ' + ('activated' if os_['activated'] else 'not activated')
            kv(s, 'Windows', ov,
               (T['green'] if os_.get('activated') else None))
        bits = []
        if sec.get('secure_boot') is not None:
            bits.append('Secure Boot ' + ('On' if sec['secure_boot'] else 'Off'))
        if sec.get('firmware'): bits.append(sec['firmware'])
        if sec.get('tpm_present'): bits.append('TPM ' + (sec.get('tpm_version') or ''))
        if bits:
            kv(s, L.get('sys_security', 'Security'), '  ·  '.join(bits))
        batt = info.get('battery', {})
        if batt.get('percent') is not None:
            st = 'Charging' if batt.get('plugged') else 'On battery'
            bv = f"{batt['percent']}%  ·  {st}"
            if batt.get('left') and not batt.get('plugged'):
                bv += f"  ·  {batt['left']} left"
            pct = batt['percent']
            kv(s, L.get('sys_battery', 'Battery'), bv,
               T['green'] if pct > 40 else (T['orange'] if pct > 15 else T['red']))
        up = os_.get('uptime') or _uptime_str()
        if up: kv(s, L.get('sys_uptime', 'Uptime'), up)
        tk.Frame(s, bg=T['panel'], height=8).pack()

    def _format_sysinfo_text(self, info):
        """Plain-text version of the system info for clipboard / support."""
        lines = [f'{DISPLAY_NAME} System Info  ·  {time.strftime("%Y-%m-%d %H:%M")}', '']
        mach = info.get('machine', {})
        if mach.get('model') or mach.get('manufacturer'):
            lines.append('System')
            for k in ('manufacturer','model','family','form','type'):
                v = mach.get(k)
                if v: lines.append(f'  {k}: {v}')
            lines.append('')
        cpu = info.get('cpu', {})
        if cpu:
            lines.append('CPU')
            for k in ('name','manufacturer','cores','threads','base_mhz','current_mhz','l3_kb','socket'):
                v = cpu.get(k)
                if v: lines.append(f'  {k}: {v}')
            lines.append('')
        ram = info.get('ram', {})
        if ram:
            lines.append('RAM')
            lines.append(f"  total: {_human_bytes(ram.get('total',0))}")
            lines.append(f"  used:  {_human_bytes(ram.get('used',0))} ({ram.get('percent',0):.0f}%)")
            for m in ram.get('modules', []):
                lines.append(f"  module: {_human_bytes(m.get('capacity',0))} @ {m.get('speed','?')} MHz  ({m.get('mfr','?')})")
            lines.append('')
        for g in info.get('gpu', []):
            lines.append(f"GPU: {g.get('name')}  ·  VRAM {_human_bytes(g.get('vram',0))}  ·  driver {g.get('driver','?')}")
        if info.get('gpu'): lines.append('')
        os_ = info.get('os', {})
        if os_:
            lines.append(f"OS: {os_.get('name','?')}  ·  build {os_.get('build','?')}  ·  {os_.get('arch','?')}")
            if os_.get('installed'): lines.append(f"Installed: {os_['installed']}")
            lines.append(f"Uptime: {os_.get('uptime','?')}")
            lines.append('')
        sec = info.get('security', {})
        if sec:
            sb = sec.get('secure_boot')
            sb_txt = ('on' if sb else 'off') if sb is not None else 'unknown'
            line = f"Secure Boot: {sb_txt}"
            if sec.get('tpm_present'):
                line += f"  ·  TPM {sec.get('tpm_version','?')}" + (
                    '' if sec.get('tpm_enabled') else ' (disabled)')
            lines.append(line); lines.append('')
        for d in info.get('drives', []):
            bits = [x for x in (_human_bytes(d['size']) if d.get('size') else '',
                                d.get('kind',''), d.get('bus','')) if x]
            lines.append(f"Drive: {d['model']}" + (('  ·  ' + '  ·  '.join(bits)) if bits else ''))
        if info.get('drives'): lines.append('')
        for d in info.get('disks', []):
            lines.append(f"Disk {d['device']}: {_human_bytes(d['used'])} / {_human_bytes(d['total'])} ({d['percent']:.0f}%)")
        if info.get('disks'): lines.append('')
        for n in info.get('net', []):
            lines.append(f"Net {n['name']}: IP {n.get('ip','?')}  MAC {n.get('mac','?')}  speed {n.get('speed_mbps','?')} Mbps")
        batt = info.get('battery', {})
        if batt.get('percent') is not None:
            state = 'charging' if batt.get('plugged') else 'on battery'
            extra = f"  ·  {batt['left']} left" if batt.get('left') else ''
            lines.append('')
            lines.append(f"Battery: {batt['percent']}%  ·  {state}{extra}"
                         + (f"  ·  {batt.get('chemistry')}" if batt.get('chemistry') else ''))
        return '\n'.join(lines)

    # ── Tools tab (v2.8): safe shortcuts to built-in Windows utilities ──
    def _tab_tools(self):
        T = self.T; L = self.L
        # header + subtitle
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, '🧰', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L.get('tools', 'Tools'), fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        # subtitle doubles as a hover hint: shows each tool's description on hover
        _default_sub = '   ' + L.get('tools_sub', '')
        sub_lbl = tk.Label(self._content, text=_default_sub, fg=T['muted'],
                           bg=T['bg'], font=('Segoe UI', 9), anchor='w')
        sub_lbl.pack(side='top', anchor='w', padx=24, fill='x')
        def _hint(tkey):
            d = L.get('desc__' + tkey, '')
            sub_lbl.config(text='   ' + d, fg=T['cyan']) if d else sub_lbl.config(
                text=_default_sub, fg=T['muted'])
        def _hint_clear():
            sub_lbl.config(text=_default_sub, fg=T['muted'])
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))
        # Tools state: search text, active category chip, starred favorites.
        # The category resets to "All" on every open; favorites persist.
        _cat = ['all']
        _favs = [k for k in (self.w.cfg.get('tools_favorites') or [])
                 if isinstance(k, str)]
        _last_key = [None]   # (query, category, favorites, layout) painted
        # Actions that ask for confirmation before running (orange badge).
        # Panel openers (DNS Boost, Speed Test, Startup Manager, ...) are
        # NOT destructive and no longer get the orange treatment.
        _CONFIRM_ACTIONS = ('clear_temp', 'empty_recyclebin', 'reset_gpu',
                            'restart_explorer', 'hibernate', 'classic_context')
        def _fold(txt):
            """Lowercase + strip accents, so 'καδος' finds 'Κάδος'."""
            return ''.join(c for c in unicodedata.normalize('NFKD', txt or '')
                           if not unicodedata.combining(c)).casefold()
        def _needs_confirm(action):
            return action[0] == 'action' and action[1] in _CONFIRM_ACTIONS
        def _desc(tkey):
            return L.get('desc__' + tkey, '')
        def _toggle_fav(tkey):
            if tkey in _favs:
                _favs.remove(tkey)
            else:
                _favs.append(tkey)
            self.w._set('tools_favorites', list(_favs))
            _paint()
        # search box + layout toggle (one row)
        sr = tk.Frame(self._content, bg=T['bg'])
        sr.pack(side='top', fill='x', padx=24, pady=(10, 2))
        # layout toggle on the right (List / Tiles)
        toggle = tk.Frame(sr, bg=T['bg']); toggle.pack(side='right', padx=(8, 0))
        _btns = {}
        def _style_toggle():
            cur = self.w.cfg.get('tools_layout', 'list')
            for m, b in _btns.items():
                if m == cur:
                    b.config(bg=T['cyan'], fg='#0d1117')
                else:
                    b.config(bg=T['panel'], fg=T['muted'])
        def _set_layout(mode):
            if self.w.cfg.get('tools_layout') == mode:
                return
            self.w._set('tools_layout', mode)
            _style_toggle(); _paint()
        for mode, icon in (('list', '≣'), ('grid', '▦')):
            b = tk.Label(toggle, text=icon, font=('Segoe UI', 13), padx=10, pady=2,
                         bg=T['panel'], fg=T['muted'], cursor='hand2')
            b.pack(side='left', padx=1)
            b.bind('<Button-1>', lambda e, m=mode: _set_layout(m))
            _btns[mode] = b
        # search field (pill) filling the rest of the row. It is built once
        # and never rebuilt by _paint, so typing keeps keyboard focus.
        sbox = tk.Frame(sr, bg=T['panel'], highlightbackground=T['line'],
                        highlightthickness=1)
        sbox.pack(side='left', fill='x', expand=True)
        _big_icon(sbox, '🔎', T['panel'], size=12).pack(
            side='left', padx=(8, 0), pady=2)
        svar = tk.StringVar()
        sentry = tk.Entry(sbox, textvariable=svar, bg=T['panel'],
                          fg=T['muted'], insertbackground=T['text'],
                          relief='flat', highlightthickness=0,
                          font=('Segoe UI', 10))
        sentry.pack(side='left', fill='x', expand=True, pady=4)
        clear_lbl = tk.Label(sbox, text='✕', bg=T['panel'], fg=T['muted'],
                             font=('Segoe UI', 10), cursor='hand2')
        _ph = [True]   # placeholder text is showing (query is really empty)
        def _query():
            return '' if _ph[0] else svar.get().strip()
        def _set_placeholder():
            _ph[0] = True
            svar.set(L.get('tool_search', 'Search tools…'))
            sentry.config(fg=T['muted'])
            clear_lbl.pack_forget()
        def _on_focus_in(_e=None):
            if _ph[0]:
                _ph[0] = False
                svar.set('')
                sentry.config(fg=T['text'])
        def _on_focus_out(_e=None):
            if not svar.get().strip():
                _set_placeholder()
                _paint()
        def _clear_search(_e=None):
            _ph[0] = False
            svar.set('')
            sentry.config(fg=T['text'])
            clear_lbl.pack_forget()
            _paint()
            sentry.focus_set()
            return 'break'
        def _on_key(_e=None):
            if _ph[0]:
                return
            if svar.get():
                clear_lbl.pack(side='right', padx=(2, 10))
            else:
                clear_lbl.pack_forget()
            _paint()
        sentry.bind('<FocusIn>', _on_focus_in)
        sentry.bind('<FocusOut>', _on_focus_out)
        sentry.bind('<KeyRelease>', _on_key)
        sentry.bind('<Escape>', _clear_search)
        clear_lbl.bind('<Button-1>', _clear_search)
        _set_placeholder()
        # category chips: All, Favorites, then the catalog categories
        # (short label = text before '&'; full name stays in the header)
        _chips = {}
        def _style_chips():
            for key, b in _chips.items():
                bg = '#1f6feb' if key == _cat[0] else T['panel']
                fg = 'white' if key == _cat[0] else T['muted']
                b.config(bg=bg)
                for ch in b.winfo_children():
                    try: ch.config(bg=bg, fg=fg)
                    except Exception: ch.config(bg=bg)
        def _set_cat(key):
            if _cat[0] == key:
                return
            _cat[0] = key
            _style_chips(); _paint()
        _chip_defs = [('all', L.get('tools_all', 'All'), None),
                      ('favorites', L.get('tools_favorites', 'Favorites'), '⭐')]
        _chip_defs += [(ck, L.get(ck, ck).split('&')[0].strip(), _ci)
                       for ck, _ci, _tools in TOOLS_CATALOG]
        _chip_rows = [tk.Frame(self._content, bg=T['bg']),
                      tk.Frame(self._content, bg=T['bg'])]
        _chip_rows[0].pack(side='top', fill='x', padx=24, pady=(8, 0))
        _chip_rows[1].pack(side='top', fill='x', padx=24, pady=(2, 2))
        for _idx, (_key, _label, _cicon) in enumerate(_chip_defs):
            b = tk.Frame(_chip_rows[0] if _idx < 6 else _chip_rows[1],
                         bg=T['panel'], cursor='hand2')
            b.pack(side='left', padx=2, pady=1)
            if _cicon:
                _big_icon(b, _cicon, T['panel'], size=12).pack(
                    side='left', padx=(8, 0), pady=1)
            tk.Label(b, text=_label, font=('Segoe UI', 9),
                     padx=8 if _cicon else 12, pady=5,
                     bg=T['panel'], fg=T['muted'],
                     cursor='hand2').pack(side='left')
            for _w in (b, *b.winfo_children()):
                _w.bind('<Button-1>', lambda e, k=_key: _set_cat(k))
            _chips[_key] = b
        _style_chips()
        # scrollable body
        TILE_W = 150
        _grid_groups = []   # [(container_frame, [tile_widgets])]

        def _relayout_grid(cols=None):
            if cols is None:
                w = canvas.winfo_width() or 400
                cols = max(1, (w - 10) // TILE_W)
            for cont, tiles in _grid_groups:
                for c in range(cols):
                    cont.grid_columnconfigure(c, weight=1, uniform='tile')
                for i, t in enumerate(tiles):
                    t.grid(row=i // cols, column=i % cols, padx=4, pady=4, sticky='nsew')
            try: canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception as _swallowed: _note('CustomizeWindow._tab_tools._relayout_grid', _swallowed)

        def _on_resize(e):
            if self.w.cfg.get('tools_layout') == 'grid' and _grid_groups:
                _relayout_grid()
        canvas, body = self._scroll_area(on_resize=_on_resize)

        def _kids(w):
            out = [w]
            for c in w.winfo_children():
                out += _kids(c)
            return out
        def _star(parent, tkey, bg):
            on = tkey in _favs
            st = tk.Label(parent, text='★', bg=bg,
                          fg=('#f5c542' if on else T['muted']),
                          font=('Segoe UI', 12), cursor='hand2')
            # Only the star toggles the favorite; it never runs the tool.
            st.bind('<Button-1>', lambda e, k=tkey: _toggle_fav(k))
            return st
        def _badge(parent, bg):
            return tk.Label(parent,
                            text=L.get('tools_confirm_badge', 'confirmation'),
                            bg=bg, fg=T['orange'], font=('Segoe UI', 8),
                            padx=6, pady=1, highlightbackground=T['orange'],
                            highlightthickness=1)
        def _hover(row, kids, tkey, action, star):
            def _enter(_e):
                for c in kids:
                    c.config(bg=T['bg2'])
                _hint(tkey)
            def _leave(_e):
                for c in kids:
                    c.config(bg=T['panel'])
                _hint_clear()
            def _click(_e): self._run_tool(action)
            for wgt in kids:
                wgt.bind('<Enter>', _enter); wgt.bind('<Leave>', _leave)
                if wgt is not star:
                    wgt.bind('<Button-1>', _click)

        def _tool_row(parent, tkey, ticon, label, action):
            confirm = _needs_confirm(action)
            row = tk.Frame(parent, bg=T['panel'], cursor='hand2')
            row.pack(fill='x', padx=10, pady=1)
            inner = tk.Frame(row, bg=T['panel']); inner.pack(fill='x', padx=8, pady=3)
            _ic = _big_icon(inner, ticon, T['panel'], size=20)
            _ic.pack(side='left', padx=(0, 4))
            texts = tk.Frame(inner, bg=T['panel'])
            texts.pack(side='left', fill='x', expand=True, padx=(2, 6))
            tk.Label(texts, text=label, bg=T['panel'],
                     fg=(T['orange'] if confirm else T['text']),
                     font=('Segoe UI', 10), anchor='w').pack(anchor='w')
            d = _desc(tkey)
            if d:
                if len(d) > 95:
                    d = d[:94].rstrip() + '…'
                tk.Label(texts, text=d, bg=T['panel'], fg=T['muted'],
                         font=('Segoe UI', 8), anchor='w').pack(anchor='w')
            tk.Label(inner, text='›', bg=T['panel'], fg=T['muted'],
                     font=('Segoe UI', 12)).pack(side='right')
            star = _star(inner, tkey, T['panel'])
            star.pack(side='right', padx=(2, 6))
            if confirm:
                _badge(inner, T['panel']).pack(side='right', padx=(2, 4))
            _hover(row, _kids(row), tkey, action, star)

        def _tool_tile(parent, tkey, ticon, label, action):
            confirm = _needs_confirm(action)
            tile = tk.Frame(parent, bg=T['panel'], cursor='hand2',
                            highlightbackground=T['line'], highlightthickness=1,
                            width=TILE_W - 14, height=96)
            tile.pack_propagate(False)
            _ic = _big_icon(tile, ticon, T['panel'], size=24)
            _ic.pack(pady=(8, 2))
            tk.Label(tile, text=label, bg=T['panel'],
                     fg=(T['orange'] if confirm else T['text']),
                     font=('Segoe UI', 8), wraplength=TILE_W - 24,
                     justify='center').pack()
            star = _star(tile, tkey, T['panel'])
            star.place(relx=1.0, x=-4, y=1, anchor='ne')
            if confirm:
                _badge(tile, T['panel']).place(relx=0.5, rely=1.0, y=-4,
                                               anchor='s')
            _hover(tile, _kids(tile), tkey, action, star)
            return tile

        def _paint(*_a):
            q = _fold(_query())
            mode = self.w.cfg.get('tools_layout', 'list')
            key = (q, _cat[0], tuple(_favs), mode)
            # Only rebuild when something actually changed. Skipping the
            # destroy+rebuild keeps the search Entry's keyboard focus alive
            # (rebuilding mid-click was stealing focus and reloading the tab).
            if key == _last_key[0]:
                return
            _last_key[0] = key
            for c in body.winfo_children():
                c.destroy()
            _grid_groups.clear()
            fav_set = set(_favs)
            def _matches(tkey):
                if not q:
                    return True
                hay = _fold(L.get(tkey, tkey)) + ' ' + _fold(_desc(tkey))
                if q in hay:
                    return True
                # Greek inflection: 'καδος' should still find 'Κάδου', so a
                # non-ASCII query also matches without its final letter.
                return (len(q) >= 4 and not q.isascii()
                        and q[:-1] in hay)
            def _fav_tools():
                return [(tkey, ticon, action)
                        for _ck, _ci, tools in TOOLS_CATALOG
                        for tkey, ticon, action in tools
                        if tkey in fav_set and _matches(tkey)]
            sections = []   # [(header_text, [(tkey, ticon, action), ...])]
            if _cat[0] == 'favorites':
                favs = _fav_tools()
                if favs:
                    sections.append(('⭐  ' + L.get('tools_favorites',
                                                  'Favorites'), favs))
            else:
                # "All" with no search: favorites pinned first, and not
                # repeated inside their own categories below.
                pin = _cat[0] == 'all' and not q and bool(fav_set)
                if pin:
                    favs = _fav_tools()
                    if favs:
                        sections.append(('⭐  ' + L.get('tools_favorites',
                                                      'Favorites'), favs))
                for cat_key, cicon, tools in TOOLS_CATALOG:
                    if _cat[0] not in ('all', cat_key):
                        continue
                    matches = [(tkey, ticon, action)
                               for tkey, ticon, action in tools
                               if _matches(tkey)
                               and not (pin and tkey in fav_set)]
                    if matches:
                        sections.append((cicon + '  ' + L.get(cat_key, cat_key),
                                         matches))
            for header, matches in sections:
                sf = tk.Frame(body, bg=T['panel']); sf.pack(fill='x', pady=(6, 4))
                hdr = tk.Frame(sf, bg=T['panel']); hdr.pack(fill='x', padx=12, pady=(8, 4))
                _hicon, _hsep, _htitle = header.partition('  ')
                if _hsep and _htitle and len(_hicon) <= 3:
                    _big_icon(hdr, _hicon, T['panel'], size=18).pack(
                        side='left', padx=(0, 4))
                    header = _htitle
                tk.Label(hdr, text=header, fg=T['cyan'],
                         bg=T['panel'], font=('Segoe UI', 12, 'bold')).pack(side='left')
                if mode == 'grid':
                    cont = tk.Frame(sf, bg=T['panel'])
                    cont.pack(fill='x', padx=10, pady=(0, 8))
                    tiles = [_tool_tile(cont, tkey, ticon, L.get(tkey, tkey), action)
                             for tkey, ticon, action in matches]
                    _grid_groups.append((cont, tiles))
                else:
                    for tkey, ticon, action in matches:
                        _tool_row(sf, tkey, ticon, L.get(tkey, tkey), action)
                    tk.Frame(sf, bg=T['panel'], height=8).pack()
            if not sections:
                if _cat[0] == 'favorites' and not q:
                    msg = L.get('tools_fav_empty',
                                'No favorites yet — tap the ★ on a tool to pin it here.')
                else:
                    msg = L.get('no_match', 'No matching tools')
                tk.Label(body, text=msg, fg=T['muted'], bg=T['bg'],
                         font=('Segoe UI', 10), wraplength=520,
                         justify='center').pack(pady=24)
            if mode == 'grid' and _grid_groups:
                self._win.after_idle(_relayout_grid)
            try: canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception as _swallowed: _note('CustomizeWindow._tab_tools._paint', _swallowed)

        _style_toggle()
        _paint()

    def _run_tool(self, action):
        """Open a tool, or run a confirmed safe action."""
        L = self.L
        kind, target = action
        if kind != 'action':
            launch_tool(action)
            return
        if target in ('dns_boost', 'dns_apply'):
            self.show_tab('dns')          # full DNS Boost panel, returns via its Back link
            return
        if target == 'port_check':
            self.show_tab('port')
            return
        if target == 'hash_check':
            self.show_tab('hash')
            return
        if target == 'qr_gen':
            self.show_tab('qr')
            return
        if target == 'password_gen':
            self.show_tab('password')
            return
        if target == 'image_convert':
            self.show_tab('imgconv')
            return
        if target == 'pomodoro':
            self.show_tab('pomodoro')
            return
        if target == 'sys_check':
            self.show_tab('syscheck')
            return
        if target == 'speed_test':
            self.show_tab('speedtest')
            return
        if target == 'disk_usage':
            self.show_tab('diskusage')
            return
        if target == 'battery_health':
            self.show_tab('battery')
            return
        if target == 'bulk_rename':
            self.show_tab('rename')
            return
        if target == 'color_picker':
            self.w.open_color_picker()
            return
        if target == 'always_on_top':
            self.w.do_always_on_top()
            return
        if target == 'startup_list':
            self.show_tab('startup')      # Startup Manager panel, returns via its Back link
            return
        if target == 'flush_dns':
            action_flush_dns()
            self._tool_toast(L.get('tt_dns', 'DNS cache flushed'))
        elif target == 'clear_temp':
            self._confirm(L.get('cf_temp_body', L.get('cf_temp', 'Delete temporary files?')),
                          self._do_clear_temp,
                          title=L.get('cf_temp_title', 'Delete temporary files?'),
                          yes_label=L.get('cf_delete', 'Delete'),
                          stats=scan_temp, danger=True)
        elif target == 'empty_recyclebin':
            self._confirm(L.get('cf_bin_body', L.get('cf_bin', 'Empty the Recycle Bin?')),
                          self._do_empty_bin,
                          title=L.get('cf_bin_title', 'Empty the Recycle Bin?'),
                          yes_label=L.get('cf_empty_bin', 'Empty bin'),
                          stats=scan_recyclebin, danger=True)
        elif target == 'reset_gpu':
            self._confirm(L.get('cf_gpu', 'Reset the graphics driver?'),
                          self._do_gpu_reset)
        elif target == 'restart_explorer':
            self._confirm(L.get('cf_expl', 'Restart Explorer? Your open File Explorer windows will close.'),
                          self._do_restart_explorer)
        elif target == 'hibernate':
            self._confirm(L.get('cf_hib', 'Hibernate the PC now? Open work will be saved.'),
                          self._do_hibernate)
        elif target == 'lock_screen':
            action_lock_screen()
        elif target == 'toggle_awake':
            on = action_toggle_awake()
            if on is not None:
                self._tool_toast(L.get('tt_awake_on', "☕ Keep awake ON — the PC won't sleep")
                                 if on else
                                 L.get('tt_awake_off', 'Keep awake off — normal power settings'))
        elif target == 'toggle_theme':
            light = action_toggle_theme()
            if light is not None:
                self._tool_toast(L.get('tt_theme_light', '☀ Light mode ✓') if light
                                 else L.get('tt_theme_dark', '🌙 Dark mode ✓'))
        elif target == 'classic_context':
            if is_classic_context():
                self._confirm(L.get('cf_ctx_off',
                    'Restore the Windows 11 right-click menu? Explorer will restart.'),
                    lambda: self._do_classic_context(False))
            else:
                self._confirm(L.get('cf_ctx_on',
                    'Switch to the classic (Windows 10) right-click menu? Explorer will restart.'),
                    lambda: self._do_classic_context(True))

    def _do_classic_context(self, enable):
        if action_classic_context(enable):
            self._tool_toast(self.L.get('tt_ctx_on', 'Classic right-click menu enabled')
                             if enable else
                             self.L.get('tt_ctx_off', 'Windows 11 right-click menu restored'))

    def _do_clear_temp(self):
        freed = action_clear_temp()
        msg = self.L.get('tt_temp', 'Temp cleared — {n}').format(
            n=_human_bytes(freed))
        self._tool_toast(msg)

    def _do_empty_bin(self):
        action_empty_recyclebin()
        self._tool_toast(self.L.get('tt_bin', 'Recycle Bin emptied'))

    def _do_gpu_reset(self):
        action_reset_gpu_driver()
        # No toast — the screen blanks for ~0.5 s; another popup would feel busy.

    def _do_restart_explorer(self):
        action_restart_explorer()

    def _do_hibernate(self):
        action_hibernate()

    def _tool_toast(self, msg):
        try:
            self.w._toast(msg)
        except Exception as _swallowed:
            _note('CustomizeWindow._tool_toast', _swallowed)

    def _open_battery_report(self):
        """System tab's "Battery report" button: the Battery health panel,
        which reads the same Windows report and can save the full HTML."""
        self.show_tab('battery')

    def _save_battery_report(self, on_done):
        """Run `powercfg /batteryreport` into Downloads and open it. Downloads,
        not %TEMP%: inside the Store container a browser can't always see
        the app's own temp/AppData paths. on_done(path|None) runs on the
        UI thread."""
        inbox = queue.SimpleQueue()
        def _bg():
            path = None
            try:
                dest = os.path.join(_downloads_dir(), 'battery-report.html')
                subprocess.run([_sys32('powercfg.exe'), '/batteryreport', '/output', dest],
                               capture_output=True, timeout=40,
                               startupinfo=_silent_startupinfo())
                if os.path.exists(dest):
                    path = dest
                    os.startfile(dest)
            except Exception as _swallowed:
                _note('CustomizeWindow._save_battery_report._bg', _swallowed)
            inbox.put(lambda: on_done(path))
        t = threading.Thread(target=_bg, daemon=True, name='BattReport')
        t.start()
        _ui_pump(self._win, inbox, t.is_alive)

    def _confirm(self, msg, on_yes, title=None, yes_label=None, stats=None,
                 danger=False):
        """Modal confirm dialog centered over the Customize window.

        With `stats` (a callable returning (bytes, files) or None, run on a
        worker thread) it first shows how much would be freed — Clear Temp
        and Empty Recycle Bin — with a counting animation, an irreversible
        warning and a specific red button. Every confirm gets the icon,
        pill buttons and keyboard rules: Esc cancels, Enter never confirms
        (the safe choice is the default)."""
        T = self.T; L = self.L
        W = 400   # fixed width so the message wraps predictably
        dlg = tk.Toplevel(self._win); dlg.overrideredirect(True)
        dlg.configure(bg=T['panel'], highlightbackground=T['line'],
                      highlightthickness=1)
        try: dlg.attributes('-topmost', True)
        except Exception as _swallowed: _note('CustomizeWindow._confirm', _swallowed)
        state = {'enabled': True, 'closed': False}
        def _close():
            if state['closed']:
                return
            state['closed'] = True
            try: dlg.grab_release()
            except Exception as _swallowed: _note('CustomizeWindow._confirm._close', _swallowed)
            try: dlg.destroy()
            except Exception as _swallowed: _note('CustomizeWindow._confirm._close', _swallowed)
        # header: icon + title/body
        head = tk.Frame(dlg, bg=T['panel']); head.pack(fill='x', padx=20, pady=(18, 0))
        _cbox = tk.Frame(head, bg='#2a1518' if danger else T['bg2'])
        _cbox.pack(side='left', anchor='n')
        _big_icon(_cbox, 'TRASH_CARD' if danger else '⚠️',
                  '#2a1518' if danger else T['bg2'],
                  size=18).pack(padx=4, pady=4)
        texts = tk.Frame(head, bg=T['panel']); texts.pack(side='left', fill='x',
                                                          expand=True, padx=(12, 0))
        tk.Label(texts, text=title or msg, fg=T['text'], bg=T['panel'],
                 font=('Segoe UI', 11, 'bold'), wraplength=W - 110,
                 justify='left').pack(anchor='w')
        if title:
            tk.Label(texts, text=msg, fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 9), wraplength=W - 110,
                     justify='left').pack(anchor='w', pady=(3, 0))
        size_lbl = count_lbl = size_cap = None
        if stats is not None:
            row = tk.Frame(dlg, bg=T['panel']); row.pack(fill='x', padx=20, pady=(14, 0))
            boxes = []
            for caption in (L.get('cf_scanning', 'Scanning…'),
                            L.get('cf_files', 'files')):
                box = tk.Frame(row, bg=T['bg'], highlightbackground=T['line'],
                               highlightthickness=1)
                box.pack(side='left', fill='x', expand=True,
                         padx=(0, 8) if not boxes else 0)
                val = tk.Label(box, text='…', fg=T['text'], bg=T['bg'],
                               font=('Segoe UI', 13, 'bold'))
                val.pack(pady=(8, 0))
                cap = tk.Label(box, text=caption, fg=T['muted'], bg=T['bg'],
                               font=('Segoe UI', 8))
                cap.pack(pady=(0, 8))
                boxes.append((val, cap))
            (size_lbl, size_cap), (count_lbl, _count_cap) = boxes
            tk.Label(dlg, text='⚠️  ' + L.get('cf_irreversible',
                                              'This cannot be undone.'),
                     fg=T['orange'], bg=T['panel'],
                     font=('Segoe UI', 9)).pack(anchor='w', padx=20, pady=(10, 0))
        # buttons: Cancel left, specific action right, equal widths, pills
        btns = tk.Frame(dlg, bg=T['panel']); btns.pack(fill='x', padx=20, pady=(16, 4))
        no = tk.Label(btns, text=L.get('cf_no', 'Cancel'), fg=T['muted'], bg=T['bg2'],
                      font=('Segoe UI', 10), padx=16, pady=7, cursor='hand2')
        no.pack(side='left', fill='x', expand=True, padx=(0, 8))
        no.bind('<Button-1>', lambda e: _close())
        yes = tk.Label(btns, text=yes_label or L.get('cf_yes', 'Yes'), fg='white',
                       bg='#da3633' if danger else '#1f6feb',
                       font=('Segoe UI', 10, 'bold'), padx=16, pady=7, cursor='hand2')
        yes.pack(side='left', fill='x', expand=True)
        def _go(_e=None):
            if not state['enabled']:
                return
            _close()
            try: on_yes()
            except Exception as _swallowed: _note('CustomizeWindow._confirm._go', _swallowed)
        yes.bind('<Button-1>', _go)
        if stats is not None:
            tk.Label(dlg, text=L.get('cf_kbd', 'Esc = Cancel · Enter does not delete'),
                     fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 8)).pack(pady=(4, 12))
        else:
            tk.Frame(dlg, bg=T['panel'], height=10).pack()
        # keyboard: Esc cancels; Enter is swallowed, never confirms
        dlg.bind('<Escape>', lambda e: _close())
        dlg.bind('<Return>', lambda e: 'break')
        dlg.bind('<KP_Enter>', lambda e: 'break')
        # height from content (width is fixed), then center over the window
        dlg.update_idletasks()
        h_ = max(120, dlg.winfo_reqheight())
        px = self._win.winfo_rootx() + (self._win.winfo_width() - W) // 2
        py = self._win.winfo_rooty() + (self._win.winfo_height() - h_) // 2
        dlg.geometry(f'{W}x{h_}+{max(0, px)}+{max(0, py)}')
        dlg.lift(); dlg.update()
        try: dlg.grab_set()
        except Exception as _swallowed: _note('CustomizeWindow._confirm', _swallowed)
        try: dlg.focus_force()
        except Exception as _swallowed: _note('CustomizeWindow._confirm', _swallowed)
        if stats is not None:
            # scan off the UI thread; the dialog stays usable (Cancel works,
            # and the action button too — the scan is only information,
            # except an empty result disables it: nothing to delete).
            inbox = queue.SimpleQueue()
            def _apply(result):
                if state['closed'] or not dlg.winfo_exists():
                    return
                size_cap.config(text=L.get('cf_freed', 'will be freed'))
                if not result:
                    size_lbl.config(text='—'); count_lbl.config(text='—')
                    return
                total, count = result
                if count == 0:
                    state['enabled'] = False
                    yes.config(fg=T['muted'], bg=T['bg2'], cursor='')
                steps = 22
                def _tick(i=1):
                    if state['closed'] or not dlg.winfo_exists():
                        return
                    f = min(1.0, i / steps)
                    size_lbl.config(text=_human_bytes(total * f))
                    count_lbl.config(text=_fmt_count(round(count * f), self.lang))
                    if f < 1.0:
                        dlg.after(35, _tick, i + 1)
                _tick()
            def _bg():
                try:
                    result = stats()
                except Exception as _swallowed:
                    _note('CustomizeWindow._confirm.stats', _swallowed)
                    result = None
                inbox.put(lambda: _apply(result))
            t = threading.Thread(target=_bg, daemon=True, name='ConfirmScan')
            t.start()
            _ui_pump(dlg, inbox, t.is_alive)

    # ── DNS Boost tab (v2.8): benchmark resolvers, no system changes ──

    # ── New tool panels: port checker, SHA-256, QR, password ────────────
    def _panel_head(self, icon, title, sub):
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, icon, T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=title, fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'],
                        bg=T['bg'], font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        if sub:
            tk.Label(self._content, text='   ' + sub, fg=T['muted'], bg=T['bg'],
                     font=('Segoe UI', 9), wraplength=520,
                     justify='left').pack(side='top', anchor='w', padx=24)
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))

    def _tool_btn(self, parent, text, command, kind='primary'):
        T = self.T
        colors = {'primary': ('white', '#1f6feb'), 'danger': ('white', '#da3633'),
                  'ghost': (T['text'], T['bg2'])}
        fg, bg = colors.get(kind, colors['primary'])
        b = tk.Label(parent, text=text, fg=fg, bg=bg,
                     font=('Segoe UI', 9, 'bold'), padx=16, pady=6,
                     cursor='hand2')
        b.bind('<Button-1>', lambda e: command())
        return b

    def _tool_entry(self, parent, width=None):
        T = self.T
        var = tk.StringVar()
        e = tk.Entry(parent, textvariable=var, bg=T['bg2'], fg=T['text'],
                     insertbackground=T['text'], relief='flat',
                     font=('Consolas', 11), width=width or 0)
        return var, e

    def _tab_port(self):
        T = self.T; L = self.L
        self._panel_head('🔌', L.get('t_port', 'Port checker'),
                         L.get('port_sub', ''))
        row = tk.Frame(self._content, bg=T['bg'])
        row.pack(side='top', fill='x', padx=24, pady=(12, 4))
        var, entry = self._tool_entry(row, width=14)
        var.set('3000')
        entry.pack(side='left', ipady=5, padx=(0, 8))
        status = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 9), wraplength=520, justify='left')
        status.pack(side='top', anchor='w', padx=24)
        canvas, body = self._scroll_area()

        def _check(_e=None):
            for ch in body.winfo_children():
                ch.destroy()
            try:
                port = int(var.get().strip())
                if not 1 <= port <= 65535:
                    raise ValueError
            except ValueError:
                status.config(text=L.get('port_invalid', ''), fg=T['orange'])
                return
            status.config(text='', fg=T['muted'])
            hits = scan_port(port)
            if not hits:
                tk.Label(body, text='✓  ' + L.get('port_free', '').format(p=port),
                         fg=T['green'], bg=T['bg'],
                         font=('Segoe UI', 10)).pack(anchor='w', padx=6, pady=8)
                return
            for hit in hits:
                card = tk.Frame(body, bg=T['panel'])
                card.pack(fill='x', padx=6, pady=3)
                inner = tk.Frame(card, bg=T['panel'])
                inner.pack(fill='x', padx=12, pady=9)
                texts = tk.Frame(inner, bg=T['panel'])
                texts.pack(side='left', fill='x', expand=True)
                tk.Label(texts, text=hit['name'], fg=T['text'], bg=T['panel'],
                         font=('Segoe UI', 11, 'bold'), anchor='w').pack(anchor='w')
                detail = (f"PID {hit['pid']} · {hit['proto']} "
                          f"{hit['addr']}:{port} {hit['status']}")
                tk.Label(texts, text=detail, fg=T['muted'], bg=T['panel'],
                         font=('Segoe UI', 9), anchor='w').pack(anchor='w')
                if hit['exe']:
                    tk.Label(texts, text=hit['exe'], fg=T['muted'],
                             bg=T['panel'], font=('Consolas', 8),
                             anchor='w').pack(anchor='w')
                if port_protected(hit['pid'], hit['name']):
                    tk.Label(inner, text=L.get('port_protected', ''),
                             fg=T['orange'], bg=T['panel'],
                             font=('Segoe UI', 8)).pack(side='right')
                else:
                    def _kill(hit=hit, port=port):
                        def _go():
                            if kill_pid(hit['pid']):
                                self._tool_toast(L.get('port_killed', '')
                                                 .format(name=hit['name'], p=port))
                            else:
                                self._tool_toast(L.get('port_kill_fail', '')
                                                 .format(name=hit['name']))
                            _check()
                        self._confirm(
                            L.get('port_confirm', '').format(
                                name=hit['name'], pid=hit['pid']),
                            _go,
                            title=L.get('port_confirm_title', '').format(
                                name=hit['name']),
                            yes_label=L.get('port_kill', 'Close app'),
                            danger=True)
                    self._tool_btn(inner, L.get('port_kill', 'Close app'),
                                   _kill, 'danger').pack(side='right')
        self._tool_btn(row, L.get('port_check', 'Check'), _check).pack(side='left')
        entry.bind('<Return>', _check)
        entry.focus_set()
        entry.select_range(0, 'end')

    def _tab_hash(self):
        T = self.T; L = self.L
        self._panel_head('🔐', L.get('t_hash', 'SHA-256 file check'),
                         L.get('hash_sub', ''))
        state = {'path': '', 'digest': ''}
        row = tk.Frame(self._content, bg=T['bg'])
        row.pack(side='top', fill='x', padx=24, pady=(12, 4))
        name_lbl = tk.Label(row, text='—', fg=T['text'], bg=T['bg'],
                            font=('Segoe UI', 10), anchor='w')
        name_lbl.pack(side='left', fill='x', expand=True)
        digest_lbl = tk.Label(self._content, text='', fg=T['cyan'], bg=T['bg'],
                              font=('Consolas', 9), wraplength=520,
                              justify='left')
        digest_lbl.pack(side='top', anchor='w', padx=24)
        erow = tk.Frame(self._content, bg=T['bg'])
        erow.pack(side='top', fill='x', padx=24, pady=(10, 4))
        evar, entry = self._tool_entry(erow)
        entry.pack(side='left', fill='x', expand=True, ipady=5, padx=(0, 8))
        result = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 10, 'bold'), wraplength=520,
                          justify='left')
        result.pack(side='top', anchor='w', padx=24, pady=(6, 0))
        tk.Label(self._content, text='   ' + L.get('hash_expected', ''),
                 fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 8)).pack(side='top', anchor='w', padx=24)

        def _compare(_e=None):
            expected = ''.join(evar.get().split()).lower()
            if not state['digest'] or not expected:
                result.config(text='', fg=T['muted'])
                return
            ok = expected == state['digest'].lower()
            result.config(text=L.get('hash_match' if ok else 'hash_mismatch', ''),
                          fg=T['green'] if ok else T['red'])
        def _choose():
            try:
                from tkinter import filedialog
                path = filedialog.askopenfilename(parent=self._win)
            except Exception:
                path = None
            if not path:
                return
            state['path'] = path; state['digest'] = ''
            name_lbl.config(
                text=f"{os.path.basename(path)} · {_human_bytes(os.path.getsize(path))}")
            digest_lbl.config(text=L.get('hash_computing', 'Calculating…'))
            result.config(text='')
            inbox = queue.SimpleQueue()
            def _bg():
                try:
                    digest = file_sha256(path)
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_hash', _swallowed)
                    digest = ''
                inbox.put(lambda: _done(digest))
            def _done(digest):
                if not digest_lbl.winfo_exists():
                    return
                state['digest'] = digest
                digest_lbl.config(text=digest or '—')
                _compare()
            t = threading.Thread(target=_bg, daemon=True, name='HashFile')
            t.start()
            _ui_pump(self._win, inbox, t.is_alive)
        def _copy():
            if state['digest']:
                try:
                    self._win.clipboard_clear()
                    self._win.clipboard_append(state['digest'])
                    self._tool_toast(L.get('hash_copied', 'Hash copied'))
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_hash._copy', _swallowed)
        self._tool_btn(row, '📂  ' + L.get('hash_choose', 'Choose file…'),
                       _choose, 'ghost').pack(side='right')
        self._tool_btn(erow, L.get('hash_compare', 'Compare'),
                       _compare).pack(side='right')
        crow = tk.Frame(self._content, bg=T['bg'])
        crow.pack(side='top', fill='x', padx=24, pady=(10, 0))
        self._tool_btn(crow, '📋  ' + L.get('hash_copy', 'Copy hash'),
                       _copy, 'ghost').pack(side='left')
        entry.bind('<Return>', _compare)
        evar.trace_add('write', lambda *_a: _compare())

    def _tab_qr(self):
        T = self.T; L = self.L
        self._panel_head('📱', L.get('t_qr', 'QR generator'),
                         L.get('qr_sub', ''))
        state = {'img': None}
        row = tk.Frame(self._content, bg=T['bg'])
        row.pack(side='top', fill='x', padx=24, pady=(12, 4))
        var, entry = self._tool_entry(row)
        entry.pack(side='left', fill='x', expand=True, ipady=5, padx=(0, 8))
        card = tk.Frame(self._content, bg=T['panel'])
        card.pack(side='top', fill='x', padx=24, pady=(10, 0))
        inner = tk.Frame(card, bg=T['panel'])
        inner.pack(fill='x', padx=14, pady=12)
        canvas = tk.Canvas(inner, width=168, height=168, bg='white',
                           highlightthickness=0)
        canvas.pack(side='left')
        side = tk.Frame(inner, bg=T['panel'])
        side.pack(side='left', fill='x', expand=True, padx=(14, 0))
        shown = tk.Label(side, text='', fg=T['text'], bg=T['panel'],
                         font=('Segoe UI', 10, 'bold'), wraplength=280,
                         justify='left', anchor='w')
        shown.pack(anchor='w')
        btns = tk.Frame(side, bg=T['panel'])
        btns.pack(anchor='w', pady=(12, 0))

        def _create(_e=None):
            text = var.get().strip()
            if not text:
                return
            img = qr_image(text)
            state['img'] = img
            shown.config(text=text)
            canvas.delete('all')
            if img is None:
                canvas.create_text(84, 84, text='—', fill='#888888')
                return
            # draw the module grid scaled to the canvas
            small = img.resize((168, 168))
            try:
                from PIL import ImageTk
                photo = ImageTk.PhotoImage(small)
                canvas._photo = photo
                canvas.create_image(0, 0, image=photo, anchor='nw')
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_qr', _swallowed)
        def _copy():
            if state['img'] is not None and copy_image_to_clipboard(state['img']):
                self._tool_toast(L.get('qr_copied', 'QR image copied'))
        def _save():
            if state['img'] is None:
                return
            try:
                from tkinter import filedialog
                path = filedialog.asksaveasfilename(
                    parent=self._win, defaultextension='.png',
                    filetypes=[('PNG', '*.png')], initialfile='qrcode.png')
            except Exception:
                path = None
            if path:
                try:
                    state['img'].save(path, 'PNG')
                    self._tool_toast(L.get('qr_saved', 'QR saved'))
                except Exception as _swallowed:
                    _note('CustomizeWindow._tab_qr._save', _swallowed)
        self._tool_btn(row, L.get('qr_create', 'Create'), _create).pack(side='right')
        self._tool_btn(btns, '📋  ' + L.get('qr_copy', 'Copy image'),
                       _copy, 'ghost').pack(side='left', padx=(0, 8))
        self._tool_btn(btns, '💾  ' + L.get('qr_save', 'Save PNG'),
                       _save, 'ghost').pack(side='left')
        entry.bind('<Return>', _create)
        var.set('https://specialdays.gr')
        _create()
        entry.focus_set()
        entry.select_range(0, 'end')

    def _tab_password(self):
        T = self.T; L = self.L
        self._panel_head('🔑', L.get('t_password', 'Password generator'),
                         L.get('pw_sub', ''))
        state = {'pw': ''}
        card = tk.Frame(self._content, bg=T['panel'])
        card.pack(side='top', fill='x', padx=24, pady=(12, 0))
        inner = tk.Frame(card, bg=T['panel'])
        inner.pack(fill='x', padx=14, pady=12)
        pw_lbl = tk.Label(inner, text='', fg=T['text'], bg=T['panel'],
                          font=('Consolas', 13, 'bold'), anchor='w')
        pw_lbl.pack(side='left', fill='x', expand=True)
        bar_bg = tk.Frame(self._content, bg=T['bg2'], height=7)
        bar_bg.pack(side='top', fill='x', padx=24, pady=(12, 2))
        bar = tk.Frame(bar_bg, bg=T['green'], height=7)
        bar.place(x=0, y=0, relwidth=0.6)
        strength = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                            font=('Segoe UI', 9))
        strength.pack(side='top', anchor='w', padx=24)
        srow = tk.Frame(self._content, bg=T['bg'])
        srow.pack(side='top', fill='x', padx=24, pady=(12, 0))
        tk.Label(srow, text=L.get('pw_length', 'Length'), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 9)).pack(side='left')
        len_var = tk.IntVar(value=16)
        len_lbl = tk.Label(srow, text='16', fg=T['text'], bg=T['bg'],
                           font=('Segoe UI', 10, 'bold'), width=3)
        len_lbl.pack(side='right')
        scale = tk.Scale(srow, from_=8, to=32, orient='horizontal',
                         variable=len_var, bg=T['bg'], fg=T['text'],
                         troughcolor=T['bg2'], highlightthickness=0,
                         showvalue=False, bd=0)
        scale.pack(side='left', fill='x', expand=True, padx=10)
        sym_var = tk.BooleanVar(value=True)
        tk.Checkbutton(self._content,
                       text=' ' + L.get('pw_symbols', 'Symbols'),
                       variable=sym_var, fg=T['text'], bg=T['bg'],
                       selectcolor=T['bg2'], activebackground=T['bg'],
                       activeforeground=T['text'], font=('Segoe UI', 9),
                       bd=0, highlightthickness=0,
                       command=lambda: _gen()).pack(
                           side='top', anchor='w', padx=24, pady=(6, 0))

        def _gen(_e=None):
            n = int(len_var.get())
            len_lbl.config(text=str(n))
            state['pw'] = make_password(n, sym_var.get())
            pw_lbl.config(text=state['pw'])
            frac = min(1.0, n / 24.0)
            bar.place_configure(relwidth=frac)
            bar.config(bg=T['green'] if n >= 16 else
                       (T['orange'] if n >= 12 else T['red']))
            strength.config(text=L.get(
                'pw_very' if n >= 20 else ('pw_strong' if n >= 16
                                           else 'pw_medium'), ''))
        def _copy():
            if not state['pw']:
                return
            try:
                self._win.clipboard_clear()
                self._win.clipboard_append(state['pw'])
                self._tool_toast(L.get('pw_copied', 'Copied'))
                pw = state['pw']
                def _clear():
                    try:
                        if self._win.clipboard_get() == pw:
                            self._win.clipboard_clear()
                    except Exception:
                        pass
                self._win.after(30000, _clear)
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_password._copy', _swallowed)
        self._tool_btn(inner, '📋  ' + L.get('pw_copy', 'Copy'),
                       _copy, 'ghost').pack(side='right')
        brow = tk.Frame(self._content, bg=T['bg'])
        brow.pack(side='top', fill='x', padx=24, pady=(14, 0))
        self._tool_btn(brow, '🔄  ' + L.get('pw_new', 'New password'),
                       _gen).pack(side='left')
        scale.config(command=lambda _v: _gen())
        _gen()

    def _tab_imgconv(self):
        T = self.T; L = self.L
        self._panel_head('🖼️', L.get('t_imgconv', 'Image converter'),
                         L.get('img_sub', ''))
        state = {'paths': [], 'fmt': 'WEBP', 'busy': False}
        row = tk.Frame(self._content, bg=T['bg'])
        row.pack(side='top', fill='x', padx=24, pady=(12, 4))
        sel_lbl = tk.Label(row, text=L.get('img_none', ''),
                           fg=T['text'], bg=T['bg'], font=('Segoe UI', 10),
                           anchor='w')
        sel_lbl.pack(side='left', fill='x', expand=True)
        chips = tk.Frame(self._content, bg=T['bg'])
        chips.pack(side='top', anchor='w', padx=24, pady=(8, 0))
        chip_btns = {}
        def _paint_chips():
            for fmt, b in chip_btns.items():
                on = fmt == state['fmt']
                b.config(bg='#1f6feb' if on else T['bg2'],
                         fg='white' if on else T['text'])
            q_scale.config(state='disabled' if state['fmt'] == 'PNG'
                           else 'normal')
        for fmt, label in (('WEBP', 'WebP'), ('JPEG', 'JPG'), ('PNG', 'PNG')):
            b = self._tool_btn(chips, label,
                               lambda f=fmt: (state.update(fmt=f),
                                              _paint_chips()), 'ghost')
            b.pack(side='left', padx=(0, 8))
            chip_btns[fmt] = b
        def _slider(label_key, lo, hi, value, resolution, fmt_fn):
            srow = tk.Frame(self._content, bg=T['bg'])
            srow.pack(side='top', fill='x', padx=24, pady=(10, 0))
            tk.Label(srow, text=L.get(label_key, ''), fg=T['muted'],
                     bg=T['bg'], font=('Segoe UI', 9)).pack(side='left')
            var = tk.IntVar(value=value)
            val_lbl = tk.Label(srow, text=fmt_fn(value), fg=T['text'],
                               bg=T['bg'], font=('Segoe UI', 10, 'bold'),
                               width=9)
            val_lbl.pack(side='right')
            scale = tk.Scale(srow, from_=lo, to=hi, resolution=resolution,
                             orient='horizontal', variable=var, bg=T['bg'],
                             fg=T['text'], troughcolor=T['bg2'],
                             highlightthickness=0, showvalue=False, bd=0,
                             command=lambda _v: val_lbl.config(
                                 text=fmt_fn(int(var.get()))))
            scale.pack(side='left', fill='x', expand=True, padx=10)
            return var, scale
        w_var, _w_scale = _slider('img_width', 640, 3840, 1920, 160,
                                  lambda v: f'{v} px')
        q_var, q_scale = _slider('img_quality', 40, 100, 85, 1,
                                 lambda v: f'{v}%')
        bar_bg = tk.Frame(self._content, bg=T['bg2'], height=7)
        bar_bg.pack(side='top', fill='x', padx=24, pady=(14, 2))
        bar = tk.Frame(bar_bg, bg=T['green'], height=7)
        bar.place(x=0, y=0, relwidth=0)
        status = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 10), wraplength=520,
                          justify='left')
        status.pack(side='top', anchor='w', padx=24)
        def _choose():
            try:
                from tkinter import filedialog
                paths = filedialog.askopenfilenames(
                    parent=self._win,
                    filetypes=[('Images', '*.jpg *.jpeg *.png *.webp '
                                         '*.bmp *.gif *.tif *.tiff')])
            except Exception:
                paths = None
            if not paths:
                return
            state['paths'] = list(paths)
            total = 0
            for p in state['paths']:
                try:
                    total += os.path.getsize(p)
                except OSError:
                    pass
            sel_lbl.config(text=L.get('img_selected', '').format(
                n=len(state['paths']), size=_human_bytes(total)))
            status.config(text='')
            bar.place_configure(relwidth=0)
        def _convert():
            if state['busy'] or not state['paths']:
                return
            state['busy'] = True
            paths = list(state['paths'])
            fmt, width, quality = state['fmt'], int(w_var.get()), int(q_var.get())
            inbox = queue.SimpleQueue()
            def _progress(i, n):
                inbox.put(lambda i=i, n=n: _show_progress(i, n))
            def _show_progress(i, n):
                if not status.winfo_exists():
                    return
                bar.place_configure(relwidth=(i / n if n else 0))
                status.config(text=L.get('img_converting', '').format(i=i, n=n),
                              fg=T['muted'])
            def _bg():
                result = convert_images(paths, fmt, width, quality, _progress)
                inbox.put(lambda: _done(result))
            def _done(result):
                state['busy'] = False
                if not status.winfo_exists():
                    return
                bar.place_configure(relwidth=1)
                pct = (round((1 - result['after'] / result['before']) * 100)
                       if result['before'] else 0)
                msg = L.get('img_done', '').format(
                    n=result['done'], before=_human_bytes(result['before']),
                    after=_human_bytes(result['after']), pct=pct)
                if result['failed']:
                    msg += '\n' + L.get('img_failed', '').format(
                        n=result['failed'])
                status.config(text=msg, fg=T['green'])
            t = threading.Thread(target=_bg, daemon=True, name='ImgConvert')
            t.start()
            _ui_pump(self._win, inbox, t.is_alive)
        self._tool_btn(row, '📂  ' + L.get('img_choose', 'Choose images…'),
                       _choose, 'ghost').pack(side='right')
        brow = tk.Frame(self._content, bg=T['bg'])
        brow.pack(side='top', fill='x', padx=24, pady=(12, 0))
        self._tool_btn(brow, '🖼  ' + L.get('img_convert', 'Convert'),
                       _convert).pack(side='left')
        _paint_chips()

    def _tab_pomodoro(self):
        T = self.T; L = self.L
        self._panel_head('🍅', L.get('t_pomodoro', 'Pomodoro'),
                         L.get('pomo_sub', ''))
        w = self.w
        ring = tk.Canvas(self._content, width=170, height=170, bg=T['bg'],
                         highlightthickness=0)
        ring.pack(side='top', pady=(10, 0))
        clock = tk.Label(self._content, text='25:00', fg=T['text'],
                         bg=T['bg'], font=('Segoe UI', 34, 'bold'))
        clock.pack(side='top')
        phase_lbl = tk.Label(self._content, text='', fg=T['muted'],
                             bg=T['bg'], font=('Segoe UI', 10))
        phase_lbl.pack(side='top')
        chips = tk.Frame(self._content, bg=T['bg'])
        chips.pack(side='top', pady=(12, 0))
        tk.Label(chips, text=L.get('pomo_focus', 'Focus') + ':',
                 fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 9)).pack(side='left', padx=(0, 8))
        chip_btns = {}
        for minutes in (15, 25, 50):
            b = self._tool_btn(
                chips, f'{minutes}′',
                lambda m=minutes: (w.pomo_set_focus(m), _paint()), 'ghost')
            b.pack(side='left', padx=(0, 8))
            chip_btns[minutes] = b
        tk.Label(chips, text=f"{L.get('pomo_break', 'Break')}: 5′",
                 fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 9)).pack(side='left', padx=(6, 0))
        brow = tk.Frame(self._content, bg=T['bg'])
        brow.pack(side='top', pady=(14, 0))
        start_btn = self._tool_btn(brow, L.get('pomo_start', 'Start'),
                                   lambda: (w.pomo_toggle(), _paint()))
        start_btn.pack(side='left', padx=(0, 8))
        self._tool_btn(brow, L.get('pomo_reset', 'Reset'),
                       lambda: (w.pomo_reset(), _paint()),
                       'ghost').pack(side='left')
        def _paint():
            if not clock.winfo_exists():
                return
            p = w._pomo
            total = (p['focus_min'] if p['phase'] == 'focus'
                     else p['break_min']) * 60
            left = w.pomo_remaining()
            frac = max(0.0, min(1.0, left / total)) if total else 0
            color = T['green'] if p['phase'] == 'break' else T['red']
            ring.delete('all')
            ring.create_oval(12, 12, 158, 158, outline=T['bg2'], width=11)
            if frac > 0:
                ring.create_arc(12, 12, 158, 158, start=90,
                                extent=-360 * frac, style='arc',
                                outline=color, width=11)
            secs = int(round(left))
            clock.config(text=f'{secs // 60:02d}:{secs % 60:02d}')
            if p['running']:
                phase_lbl.config(text=L.get(
                    'pomo_focusing' if p['phase'] == 'focus'
                    else 'pomo_breaking', ''))
                start_btn.config(text=L.get('pomo_pause', 'Pause'))
            elif p['active']:
                phase_lbl.config(text=L.get('pomo_paused', 'Paused'))
                start_btn.config(text=L.get('pomo_resume', 'Resume'))
            else:
                phase_lbl.config(text=L.get('pomo_ready', 'Ready to focus'))
                start_btn.config(text=L.get('pomo_start', 'Start'))
            for minutes, b in chip_btns.items():
                on = minutes == p['focus_min']
                b.config(bg='#1f6feb' if on else T['bg2'],
                         fg='white' if on else T['text'])
        def _tick():
            if not clock.winfo_exists():
                return
            _paint()
            self._win.after(500, _tick)
        _paint()
        self._win.after(500, _tick)

    def _tab_syscheck(self):
        T = self.T; L = self.L
        self._panel_head('🩺', L.get('t_syscheck', 'Restore & system check'),
                         L.get('sys_sub', ''))
        state = self.w._syscheck
        if _is_msix():
            tk.Label(self._content, text=L.get('sys_msix', ''),
                     fg=T['orange'], bg=T['bg'], font=('Segoe UI', 10),
                     wraplength=520, justify='left').pack(
                         side='top', anchor='w', padx=24, pady=14)
            return
        def _card(icon, title_key, desc_key, btn_key, command):
            card = tk.Frame(self._content, bg=T['panel'])
            card.pack(side='top', fill='x', padx=24, pady=(12, 0))
            inner = tk.Frame(card, bg=T['panel'])
            inner.pack(fill='x', padx=14, pady=12)
            texts = tk.Frame(inner, bg=T['panel'])
            texts.pack(side='left', fill='x', expand=True)
            tk.Label(texts, text=icon + '  ' + L.get(title_key, ''),
                     fg=T['text'], bg=T['panel'],
                     font=('Segoe UI', 11, 'bold'), anchor='w').pack(anchor='w')
            tk.Label(texts, text=L.get(desc_key, ''), fg=T['muted'],
                     bg=T['panel'], font=('Segoe UI', 9), wraplength=380,
                     justify='left', anchor='w').pack(anchor='w', pady=(2, 0))
            self._tool_btn(inner, L.get(btn_key, ''), command).pack(
                side='right', padx=(10, 0))
            return card
        status = tk.Label(self._content, text='', fg=T['muted'], bg=T['bg'],
                          font=('Segoe UI', 10), wraplength=520,
                          justify='left')
        def _show(text, color=None):
            if status.winfo_exists():
                status.config(text=text, fg=color or T['muted'])
        def _result_text():
            return {'ok': (L.get('sys_check_ok', ''), T['green']),
                    'restart': (L.get('sys_check_restart', ''), T['green']),
                    'fail': (L.get('sys_check_fail', ''), T['orange'])}
        def _paint_state():
            if state['running']:
                _show(L.get('sys_check_dism' if state['stage'] == 'dism'
                            else 'sys_check_sfc', ''))
            elif state['result'] in _result_text():
                text, color = _result_text()[state['result']]
                _show(text, color)
        def _restore_point():
            def _go():
                _show(L.get('sys_rp_btn', 'Create') + '…')
                inbox = queue.SimpleQueue()
                def _bg():
                    ok = create_restore_point()
                    inbox.put(lambda: _show(
                        L.get('sys_rp_done' if ok else 'sys_rp_fail', ''),
                        T['green'] if ok else T['orange']))
                t = threading.Thread(target=_bg, daemon=True,
                                     name='RestorePoint')
                t.start()
                _ui_pump(self.w.root, inbox, t.is_alive)
            self._confirm(L.get('sys_rp_confirm', ''), _go,
                          title=L.get('sys_rp_title', ''),
                          yes_label=L.get('sys_rp_btn', 'Create'))
        def _sys_check():
            if state['running']:
                _paint_state()
                return
            def _go():
                state.update(running=True, stage='sfc', result='')
                _paint_state()
                inbox = queue.SimpleQueue()
                def _bg():
                    result = run_syscheck(
                        lambda stage: state.update(stage=stage))
                    if result is None:
                        code = 'fail'
                    elif 3010 in result:
                        code = 'restart'
                    elif result == (0, 0):
                        code = 'ok'
                    else:
                        code = 'fail'
                    state.update(running=False, stage='', result=code)
                    def _done():
                        text, color = _result_text()[code]
                        _show(text, color)
                        self.w._toast(text, ms=5000)
                    inbox.put(_done)
                t = threading.Thread(target=_bg, daemon=True, name='SysCheck')
                t.start()
                # pump on the bar root: the scan (and its toast) must
                # survive this panel/window being closed meanwhile
                _ui_pump(self.w.root, inbox, t.is_alive)
            self._confirm(L.get('sys_check_confirm', ''), _go,
                          title=L.get('sys_check_title', ''),
                          yes_label=L.get('sys_check_btn', 'Check'))
        _card('⏮', 'sys_rp', 'sys_rp_desc', 'sys_rp_btn', _restore_point)
        _card('🩺', 'sys_check', 'sys_check_desc', 'sys_check_btn',
              _sys_check)
        status.pack(side='top', anchor='w', padx=24, pady=(14, 0))
        _paint_state()
        def _poll():
            if not status.winfo_exists():
                return
            if state['running']:
                _paint_state()
            self._win.after(1500, _poll)
        self._win.after(1500, _poll)

    def _tab_dns(self):
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, '🛰️', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text='DNS Boost', fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        # back to Tools (DNS Boost lives inside the Tools tab now)
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        tk.Label(self._content, text='   ' + L.get('dns_sub', ''), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 9)).pack(side='top', anchor='w', padx=24)
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))
        # action row
        ar = tk.Frame(self._content, bg=T['bg'])
        ar.pack(side='top', fill='x', padx=24, pady=(12, 6))
        find_btn = tk.Label(ar, text='🚀  ' + L.get('dns_find', 'Find fastest DNS'),
                            fg='white', bg=T['cyan'], font=('Segoe UI', 10, 'bold'),
                            padx=16, pady=8, cursor='hand2')
        find_btn.pack(side='left')
        status = tk.Label(ar, text='', fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9))
        status.pack(side='left', padx=12)
        # bottom: open network settings + how-to (packed before the scroll body
        # so it always stays visible at the bottom)
        bottom = tk.Frame(self._content, bg=T['bg'])
        bottom.pack(side='bottom', fill='x', padx=24, pady=(4, 12))
        # how-to above the button, full width: beside it, a fixed 420 px
        # wrap ran past the window and hid the end of the text
        howto = tk.Label(bottom, text=L.get('dns_howto', ''), fg=T['muted'], bg=T['bg'],
                         font=('Segoe UI', 8), wraplength=420, justify='left', anchor='w')
        howto.pack(side='top', anchor='w', fill='x', pady=(0, 6))
        howto.bind('<Configure>', lambda e: howto.configure(wraplength=max(200, e.width - 8)))
        opennet = tk.Label(bottom, text='🪛  ' + L.get('dns_opennet', 'Open network settings'),
                           fg=T['cyan'], bg=T['panel'], font=('Segoe UI', 9),
                           padx=12, pady=6, cursor='hand2')
        opennet.pack(side='top', anchor='w')
        opennet.bind('<Button-1>', lambda e: launch_tool(('applet', 'ncpa.cpl')))
        if _is_msix():
            tk.Label(bottom, text='ℹ ' + L.get('dns_msix', ''),
                     fg=T['muted'], bg=T['bg'], font=('Segoe UI', 8),
                     wraplength=420, justify='left').pack(
                         side='top', anchor='w', pady=(6, 0))
        else:
            revert = tk.Label(bottom,
                              text='↩  ' + L.get('dns_revert', 'Back to automatic'),
                              fg=T['cyan'], bg=T['panel'],
                              font=('Segoe UI', 9), padx=12, pady=6,
                              cursor='hand2')
            revert.pack(side='top', anchor='w', pady=(6, 0))
            revert.bind('<Button-1>', lambda e: _apply_dns(None, ''))
        # results area (scrollable)
        canvas, body = self._scroll_area()

        def _copy(ip):
            try:
                self._win.clipboard_clear(); self._win.clipboard_append(ip)
                self.w._toast(L.get('dns_copied', 'Copied'))
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_dns._copy', _swallowed)

        def _ms(v):
            return f'{v:.0f} ms' if v is not None else '—'

        def _addr_line(parent, bg, tag, addr, ms, val_color):
            ln = tk.Frame(parent, bg=bg); ln.pack(fill='x', pady=1)
            tk.Label(ln, text=tag, fg=T['muted'], bg=bg, font=('Segoe UI', 8),
                     width=5, anchor='w').pack(side='left')
            tk.Label(ln, text=addr, fg=T['text'], bg=bg, font=('Consolas', 9),
                     anchor='w').pack(side='left')
            cp = tk.Label(ln, text='📋', fg=T['cyan'], bg=bg, font=('Segoe UI', 9),
                          cursor='hand2', padx=6)
            cp.pack(side='right')
            cp.bind('<Button-1>', lambda e, ip=addr: _copy(ip))
            tk.Label(ln, text=_ms(ms), fg=val_color, bg=bg, font=('Segoe UI', 9),
                     width=8, anchor='e').pack(side='right', padx=6)

        def _apply_dns(servers, label):
            # servers=None -> back to automatic (router DHCP)
            if servers:
                title = L.get('dns_confirm_title', '').format(ip=servers[0])
                body = L.get('dns_confirm', '')
            else:
                title = L.get('dns_revert_title', '')
                body = L.get('dns_revert_body', '')
            def _go():
                status.config(text='⏳')
                inbox2 = queue.SimpleQueue()
                def _bg():
                    ok = _dns_apply_elevated(servers)
                    inbox2.put(lambda: _done(ok))
                def _done(ok):
                    if not status.winfo_exists():
                        return
                    status.config(text='')
                    if ok:
                        self._tool_toast(
                            L.get('dns_applied', '').format(ip=servers[0])
                            if servers else L.get('dns_reverted', ''))
                        _start()      # re-benchmark with the new resolver
                    else:
                        self._tool_toast(L.get('dns_apply_fail', ''))
                t = threading.Thread(target=_bg, daemon=True, name='DnsApply')
                t.start()
                _ui_pump(self._win, inbox2, t.is_alive)
            self._confirm(body, _go, title=title,
                          yes_label=L.get('dns_apply', 'Apply'))
        def _render(results, ipv6_ok):
            for c in body.winfo_children():
                c.destroy()
            # the fastest badge goes to the quickest non-current resolver
            best_i = None
            for i, r in enumerate(results):
                if not r[5] and r[2] is not None:
                    best_i = i; break
            for idx, (name, v4, v4ms, v6, v6ms, is_cur) in enumerate(results):
                best = idx == best_i
                rowbg = T['bg2'] if (best or is_cur) else T['panel']
                hicol = T['cyan'] if is_cur else (T['green'] if best else T['text'])
                row = tk.Frame(body, bg=rowbg); row.pack(fill='x', pady=2)
                hd = tk.Frame(row, bg=rowbg); hd.pack(fill='x', padx=12, pady=(7, 2))
                tk.Label(hd, text=name, fg=hicol, bg=rowbg,
                         font=('Segoe UI', 10, 'bold' if (best or is_cur) else 'normal'),
                         anchor='w').pack(side='left')
                if is_cur:
                    tk.Label(hd, text='📍 ' + L.get('dns_current', 'Current'), fg=T['cyan'],
                             bg=rowbg, font=('Segoe UI', 8, 'bold')).pack(side='left', padx=10)
                elif best:
                    tk.Label(hd, text='⚡ ' + L.get('dns_best', 'Fastest'), fg=T['green'],
                             bg=rowbg, font=('Segoe UI', 8, 'bold')).pack(side='left', padx=10)
                if not is_cur and not _is_msix():
                    _prov = next((pr for pr in DNS_PROVIDERS
                                  if pr[0] == name), None)
                    if _prov:
                        ab = tk.Label(hd, text=L.get('dns_apply', 'Apply'),
                                      fg='white', bg='#1f6feb',
                                      font=('Segoe UI', 8, 'bold'),
                                      padx=12, pady=3, cursor='hand2')
                        ab.pack(side='right')
                        ab.bind('<Button-1>',
                                lambda e, pr=_prov: _apply_dns(
                                    [pr[1][0], pr[2][0]], pr[0]))
                bf = tk.Frame(row, bg=rowbg); bf.pack(fill='x', padx=12, pady=(0, 7))
                _addr_line(bf, rowbg, 'IPv4', v4, v4ms, hicol)
                if v6:
                    _addr_line(bf, rowbg, 'IPv6', v6, v6ms, T['text'])
            if not ipv6_ok:
                tk.Label(body, text='ℹ ' + L.get('dns_no_ipv6', 'IPv6 not available'),
                         fg=T['muted'], bg=T['bg'], font=('Segoe UI', 8),
                         wraplength=440, justify='left').pack(anchor='w', pady=(8, 0))
            try: canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception as _swallowed: _note('CustomizeWindow._tab_dns._render', _swallowed)

        inbox = queue.SimpleQueue()   # worker -> UI thread, see _ui_pump
        def _worker():
            ipv6 = _ipv6_available()
            results = []
            total = len(DNS_PROVIDERS)
            for i, (name, v4s, v6s) in enumerate(DNS_PROVIDERS):
                if self._win is None:
                    return   # window closed
                inbox.put(lambda i=i: status.config(
                    text=f"{L.get('dns_testing', 'Testing…')}  {i+1}/{total}")
                    if status.winfo_exists() else None)
                a = benchmark_dns(v4s[0], False)
                b = benchmark_dns(v6s[0], True) if ipv6 else None
                results.append([name, v4s[0], a, v6s[0], b, False])
            results.sort(key=lambda r: (r[2] is None, r[2] if r[2] is not None else 9e9))
            # prepend the machine's current DNS server(s) for comparison
            cur_rows = []
            for ip in get_current_dns()[:2]:
                ms = benchmark_dns(ip, False)
                cur_rows.append([L.get('dns_current', 'Current'), ip, ms, '', None, True])
            results = cur_rows + results
            def _finish():
                if not status.winfo_exists():
                    return
                _render(results, ipv6)
                status.config(text='')
                find_btn.config(text='🔄  ' + L.get('dns_again', 'Test again'))
                self._dns_running = False
            inbox.put(_finish)

        def _start(_e=None):
            if getattr(self, '_dns_running', False):
                return
            self._dns_running = True
            status.config(text=L.get('dns_testing', 'Testing…'))
            find_btn.config(text='⏳  ' + L.get('dns_testing', 'Testing…'))
            t = threading.Thread(target=_worker, daemon=True)
            t.start()
            _ui_pump(self._win, inbox, t.is_alive)
        find_btn.bind('<Button-1>', _start)

    def _tab_startup(self):
        T = self.T; L = self.L
        f = tk.Frame(self._content, bg=T['bg'])
        f.pack(side='top', fill='x', padx=24, pady=(14, 2))
        _big_icon(f, '🌅', T['bg'], size=18).pack(side='left', padx=(0, 4))
        tk.Label(f, text=L.get('startup_title', 'Startup Manager'), fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 12, 'bold')).pack(side='left')
        # back to Tools (Startup Manager lives inside the Tools tab)
        back = tk.Label(f, text='←  ' + L.get('tools', 'Tools'), fg=T['cyan'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2')
        back.pack(side='right')
        back.bind('<Button-1>', lambda e: self.show_tab('tools'))
        tk.Label(self._content, text='   ' + L.get('startup_sub', ''), fg=T['muted'],
                 bg=T['bg'], font=('Segoe UI', 9)).pack(side='top', anchor='w', padx=24)
        tk.Frame(self._content, bg=T['line'], height=1).pack(
            side='top', fill='x', padx=24, pady=(6, 0))
        # summary count (left) + refresh (right)
        ar = tk.Frame(self._content, bg=T['bg'])
        ar.pack(side='top', fill='x', padx=24, pady=(10, 4))
        count_lbl = tk.Label(ar, text='', fg=T['muted'], bg=T['bg'], font=('Segoe UI', 9))
        count_lbl.pack(side='left')
        refresh_btn = tk.Label(ar, text='🔄  ' + L.get('startup_refresh', 'Refresh'),
                               fg=T['cyan'], bg=T['panel'], font=('Segoe UI', 9),
                               padx=12, pady=5, cursor='hand2')
        refresh_btn.pack(side='right')
        # scrollable body
        canvas, body = self._scroll_area()

        SRC_LABEL = {
            'HKCU': 'HKCU', 'HKLM': 'HKLM', 'HKLM32': 'HKLM (32-bit)',
            'folder': L.get('startup_src_folder', 'Startup folder'),
            'common': L.get('startup_src_common', 'Common Startup folder'),
        }
        SRC_COLOR = {
            'HKCU': T['cyan'], 'HKLM': T['orange'], 'HKLM32': T['orange'],
            'folder': T['green'], 'common': T['orange'],
        }

        def _load():
            for c in body.winfo_children():
                c.destroy()
            items = collect_startup_items()
            count_lbl.config(
                text=L.get('startup_count', '{} apps start with Windows').format(len(items)))
            if not items:
                tk.Label(body, text=L.get('startup_empty', 'No startup entries found.'),
                         fg=T['muted'], bg=T['bg'], font=('Segoe UI', 10)).pack(pady=24)
            else:
                for it in items:
                    _row(body, it)
            try: canvas.configure(scrollregion=canvas.bbox('all'))
            except Exception as _swallowed: _note('CustomizeWindow._tab_startup._load', _swallowed)

        def _remove(it):
            def _go():
                ok = action_remove_startup_item(it['key'])
                self._tool_toast(L.get('startup_removed', 'Removed from startup ✓') if ok
                                 else L.get('startup_admin', 'Needs admin'))
                _load()
            self._confirm(
                L.get('startup_confirm', 'Remove "{}" from startup?').format(it['name']),
                _go, danger=True)

        def _row(parent, it):
            row = tk.Frame(parent, bg=T['panel']); row.pack(fill='x', padx=10, pady=2)
            inner = tk.Frame(row, bg=T['panel']); inner.pack(fill='x', padx=10, pady=7)
            top = tk.Frame(inner, bg=T['panel']); top.pack(fill='x')
            tk.Label(top, text='🚀', bg=T['panel'], fg=T['text'],
                     font=('Segoe UI', 11), width=2).pack(side='left')
            tk.Label(top, text=it['name'], bg=T['panel'], fg=T['text'],
                     font=('Segoe UI', 10, 'bold'), anchor='w').pack(side='left', padx=(2, 8))
            tk.Label(top, text=SRC_LABEL.get(it['source'], it['source']), bg=T['panel'],
                     fg=SRC_COLOR.get(it['source'], T['muted']),
                     font=('Segoe UI', 8, 'bold')).pack(side='left')
            if it['exists'] is False:
                tk.Label(top, text='⚠ ' + L.get('startup_missing', 'Target not found'),
                         bg=T['panel'], fg=T['red'], font=('Segoe UI', 8, 'bold')
                         ).pack(side='left', padx=(8, 0))
            if it['editable']:
                act = tk.Label(top, text='⛔  ' + L.get('startup_disable', 'Disable'),
                               bg=T['panel'], fg=T['orange'], font=('Segoe UI', 9),
                               cursor='hand2')
                act.bind('<Button-1>', lambda e, it=it: _remove(it))
            else:
                act = tk.Label(top, text='🔒 ' + L.get('startup_admin', 'Needs admin'),
                               bg=T['panel'], fg=T['muted'], font=('Segoe UI', 8))
            act.pack(side='right')
            cmd = it.get('command') or ''
            if cmd:
                tk.Label(inner, text=cmd, bg=T['panel'], fg=T['muted'],
                         font=('Consolas', 8), anchor='w', wraplength=560,
                         justify='left').pack(fill='x', pady=(3, 0))

        refresh_btn.bind('<Button-1>', lambda e: _load())
        _load()

    def _tab_about(self):
        T = self.T; L = self.L
        body = tk.Frame(self._content, bg=T['bg']); body.pack(fill='both', expand=True)
        # emblem
        try:
            emb = tk.PhotoImage(file=os.path.join(_base_dir(), 'icons', 'tray.png'))
            self._about_emb = emb
            tk.Label(body, image=emb, bg=T['bg']).pack(pady=(28, 8))
        except Exception as _swallowed:
            _note('CustomizeWindow._tab_about', _swallowed)
        tk.Label(body, text=DISPLAY_NAME, fg=T['text'], bg=T['bg'],
                 font=('Segoe UI', 22, 'bold')).pack()
        tk.Label(body, text=L['version'] + ' ' + VERSION, fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 10)).pack(pady=(0, 4))
        # the diagnostics log: what a user can send along with a bug report
        lp = _log_path()
        has_log = bool(lp) and os.path.exists(lp)
        diag = tk.Frame(body, bg=T['bg'],
                        cursor='hand2' if has_log else '')
        diag.pack(pady=(0, 6))
        _big_icon(diag, '📄', T['bg'], size=12).pack(side='left', padx=(0, 4))
        _diag_lbl = tk.Label(diag, text=L.get('diag_open', 'Diagnostics log')
                        + ('' if has_log else '  ·  ' + L.get('diag_empty', 'nothing logged')),
                        fg=T['cyan'] if has_log else T['muted'], bg=T['bg'],
                        font=('Segoe UI', 9), cursor='hand2' if has_log else '')
        _diag_lbl.pack(side='left')
        def _open_log(_e=None):
            try:
                if lp and os.path.exists(lp):
                    subprocess.Popen([_explorer_exe(), '/select,', _real_path(lp)])
                else:
                    os.startfile(_real_path(CONFIG_DIR))
            except Exception as _swallowed:
                _note('CustomizeWindow._tab_about._open_log', _swallowed)
        for _w in (diag, *_diag_lbl.master.winfo_children()):
            _w.bind('<Button-1>', _open_log)
        tk.Label(body, text="© 2026 Fokion Papanikolaou", fg=T['muted'], bg=T['bg'],
                 font=('Segoe UI', 9)).pack(pady=(0, 18))
        # ── link icons in a single horizontal row ──
        lrow = tk.Frame(body, bg=T['bg']); lrow.pack(pady=12)
        def link_btn(icon, text, url=None, command=None):
            b = tk.Frame(lrow, bg=T['panel'], cursor='hand2')
            b.pack(side='left', padx=6)
            _ic = _big_icon(b, icon, T['panel'], size=20)
            _ic.pack(padx=22, pady=(8, 0))
            _tx = tk.Label(b, text=text, fg=T['text'], bg=T['panel'],
                           font=('Segoe UI', 10), cursor='hand2')
            _tx.pack(padx=22, pady=(0, 8))
            def _go(_e=None):
                command() if command else webbrowser.open(url)
            def _hov(bg, fg):
                b.config(bg=bg)
                for _w in (_ic, _tx):
                    _w.config(bg=bg)
                _tx.config(fg=fg)
            for _w in (b, _ic, _tx):
                _w.bind('<Button-1>', _go)
                _w.bind('<Enter>', lambda e: _hov(T['bg2'], T['cyan']))
                _w.bind('<Leave>', lambda e: _hov(T['panel'], T['text']))
        link_btn('🏪', L['store'].replace('Microsoft ', ''),
                 'https://apps.microsoft.com/detail/9P128R4SVXLC')
        link_btn('🐙', 'GitHub',
                 'https://github.com/FokionPapanikolaou/PulseDeck')
        link_btn('🌐', L['website'],
                 'https://fokionpapanikolaou.github.io/PulseDeck/')
        # ── rate: opens the Store review page directly (deep link in MSIX) ──
        link_btn('⭐', L.get('rate', 'Rate'),
                 command=lambda: self.w._open_review())
        # ── donate: direct in-window buttons (no extra popup) ──
        _don = tk.Frame(body, bg=T['bg']); _don.pack(pady=(18, 6))
        _big_icon(_don, '💜', T['bg'], size=14).pack(side='left', padx=(0, 4))
        tk.Label(_don, text=L['donate'], fg='#d8b6ff', bg=T['bg'],
                 font=('Segoe UI', 11, 'bold')).pack(side='left')
        drow = tk.Frame(body, bg=T['bg']); drow.pack()
        def pay_btn(text, url, bbg, bfg, hbg):
            b = tk.Label(drow, text=text, fg=bfg, bg=bbg,
                         font=('Segoe UI', 10, 'bold'), padx=22, pady=8,
                         cursor='hand2')
            b.pack(side='left', padx=6)
            b.bind('<Button-1>', lambda e: webbrowser.open(url))
            b.bind('<Enter>', lambda e: b.config(bg=hbg))
            b.bind('<Leave>', lambda e: b.config(bg=bbg))
        pay_btn('PayPal',
                'https://www.paypal.com/donate/?hosted_button_id=PHZG592VLQAFA',
                '#0070ba', '#ffffff', '#1a8ad4')
        pay_btn('Revolut',
                'https://revolut.me/fokionpap',
                '#191c1f', '#ffffff', '#33383d')


# ── Widget ─────────────────────────────────────────────────────────────
FONT_SCALES = {'small': (9, 7), 'normal': (12, 10), 'large': (14, 12)}

class Widget:
    COLORS = {'up': '#3fb950', 'dn': '#79c0ff', 'sep': '#2d333b'}

    def __init__(self):
        self._first_run = not os.path.exists(CONFIG_PATH)
        self.cfg = load_config()
        # the earthquake cell was removed in 2.8.5 - drop it from any saved
        # order so an old config can't ask for a cell that no longer exists
        if isinstance(self.cfg.get('cell_order'), list):
            self.cfg['cell_order'] = [c for c in self.cfg['cell_order']
                                      if c != 'quake']
        self.lang = self.cfg.get('language') or detect_language()
        if self.lang not in T:
            self.lang = 'en'
        self.root = tk.Tk()
        # Safety net: never let a stray callback error crash the widget
        def _rce(exc, val, tb):
            try:
                _note('tk-callback', val, tb=True)   # once per distinct bug
            except Exception:
                pass
        self.root.report_callback_exception = _rce
        self._micons = self._load_menu_icons()
        self._wx_icons = {}     # filled in _build_ui, once self.bg is known
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self._apply_bg_mode()

        # Every hardware read below is wrapped: a single failing reader (a
        # missing PDH counter, a stripped-down VM image, a quirky GPU driver,
        # an OS without disk I/O, …) must NEVER stop the app from starting.
        # When a value can't be read it falls back to a safe default; the
        # cell that needs it then shows "—" instead of crashing the widget.
        try:    _, taskbar_h, _ = get_taskbar_info()
        except Exception: taskbar_h = 40
        self.H = taskbar_h or 40

        self._net = _NetSampler(lambda: self.cfg.get('interval', 1000))
        self._net.start()
        try:    self._prev_disk = psutil.disk_io_counters()
        except Exception: self._prev_disk = None
        # tooltip + per-disk + process-sampler state
        self._perdisk_prev = None
        self._perdisk_rates = {}        # {disk: (read_bytes_s, write_bytes_s)}
        self._percpu = []
        self._proc_top = {'cpu': [], 'mem': []}
        self._tip = None
        self._tip_hide_job = None
        self._tip_cells = []            # [(frame, kind, extra), ...]
        self._disk_lbls = {}            # {drive: label}
        self._update_tag = None         # set if a newer GitHub release exists
        try:    self._has_batt = psutil.sensors_battery() is not None
        except Exception: self._has_batt = False
        self._gpu = None
        self._gpu_mem = None
        try:    self._vram_total = get_total_vram_gb()
        except Exception: self._vram_total = None
        self._gpu_counter = None
        self._gpu_running = False
        # CpuFreq opens a PDH counter query, which costs ~350 ms the first
        # time (it loads the perf-counter providers) - a quarter of start-up.
        # Build it on a thread; the GHz label shows the fallback until then.
        class _NoFreq:
            ok = False
            def read_ghz(self): return None
        self._cpufreq = _NoFreq()
        def _load_freq():
            try:
                self._cpufreq = CpuFreq()
            except Exception as _swallowed:
                _note('Widget.__init__._load_freq', _swallowed)
        threading.Thread(target=_load_freq, daemon=True, name='CpuFreqInit').start()
        self._weather = None
        self._weather_running = False
        self._weather_dirty = False
        # power (v2.7) — name lookups go through the registry/WMI; tolerate failure
        try:    self._cpu_name_cached = get_cpu_name()
        except Exception: self._cpu_name_cached = ''
        try:    self._gpu_name_cached = get_gpu_name()
        except Exception: self._gpu_name_cached = ''
        self._power = None             # last {'cpu','gpu','total','source','cpu_tdp','gpu_tdp'} or None
        # slow-hardware poller (keeps _update_tick non-blocking)
        self._slow = _SlowPoller()
        self._slow.wifi_wanted = bool(self.cfg.get('show_wifi'))
        self._slow.start()
        # history + data usage (v2.12)
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
        except OSError:
            pass
        self._usage = _UsageStore(os.path.join(CONFIG_DIR, 'netusage.json'))
        self._history = _HistoryStore(os.path.join(CONFIG_DIR, 'history.csv'),
                                      self._usage, self._history_sample)
        self._history.start()
        # connection quality + outages (v2.15)
        self._conn = None
        if self.cfg.get('conn_monitor', True):
            self._start_conn_monitor()
        # battery health for the battery tooltip: one powercfg run, off the
        # UI thread and well after start-up (laptops only)
        self._batt_health = None
        if self._has_batt:
            def _read_health():
                time.sleep(30)
                try:
                    rep = battery_report()
                    b = next((x for x in rep['batteries'] if x.get('design') and x.get('full')), None)
                    if b:
                        self._batt_health = int(round(min(100.0, b['full'] / float(b['design']) * 100)))
                except Exception as _swallowed:
                    _note('Widget.__init__._read_health', _swallowed)
            threading.Thread(target=_read_health, daemon=True, name='BattHealthInit').start()
        # global hotkeys (v2.13) — the picker and always-on-top also have
        # Tools-tab buttons, so a chord already taken by another app just
        # shows as unavailable instead of breaking the feature
        self._picker = None
        self._hotkeys = None
        if self.cfg.get('hotkeys_on', True):
            try:
                self._hotkeys = _HotkeyManager(self.root)
                self._hotkeys.bind('colorpicker', self.open_color_picker)
                self._hotkeys.bind('alwaysontop', self.do_always_on_top)
                self._hotkeys.start()
            except Exception:
                self._hotkeys = None
        # customize window (v2.6)
        self._customize = None
        # Pomodoro timer (Tools): in-memory only; the bar shows a cell
        # while it runs or is paused. 'left' is seconds remaining when
        # paused; while running, 'deadline' (monotonic) is the truth.
        self._pomo = {'phase': 'focus', 'focus_min': 25, 'break_min': 5,
                      'left': 25 * 60, 'deadline': None,
                      'running': False, 'active': False}
        self.lbl_pomo = None
        # Restore & system check state, so reopening the panel mid-scan
        # still shows the stage/result (the scan outlives the panel)
        self._syscheck = {'running': False, 'stage': '', 'result': ''}
        # rolling history for sparklines
        from collections import deque
        self._hist = {'cpu': deque(maxlen=32), 'ram': deque(maxlen=32),
                      'gpu': deque(maxlen=32), 'net': deque(maxlen=32)}
        # armed/fired state per metric, for the perf-alert toasts below —
        # hysteresis (fire-threshold vs a lower clear-threshold) so one
        # sustained spike sends exactly one toast instead of one per tick
        self._alert_fired = {'cpu': False, 'ram': False, 'batt': False, 'data': False}
        self._pending_rebuild = False
        self._rgb_targets = []
        self._sep_labels = []
        self._rgb_hue = 0.0
        self._rgb_color = '#39ff14'
        self._visible = True
        self._build_ui()
        self._bind_events()
        self._position()
        self._ensure_gpu_thread()
        self._ensure_weather_thread()

        self._update()
        self._animate()
        self._foreground_loop()
        self._setup_tray()
        threading.Thread(target=self._proc_sampler, daemon=True).start()
        threading.Thread(target=self._update_check_worker, daemon=True).start()
        # adapt the chroma key to the real taskbar colour (kills dark fringes).
        # Sample twice: an early pass for the common case, and a later one to
        # self-correct if the taskbar hadn't finished repainting yet (which on
        # a fast relaunch left a dark box behind the numbers).
        self.root.after(400, self._adapt_key_color)
        self.root.after(2000, self._adapt_key_color)
        # release the cold start-up pages once the UI has settled, then
        # keep doing it slowly (opening/closing Settings allocates a lot)
        self.root.after(6000, self._trim_loop)
        # and once more after a minute: the weather fetch and update check
        # (the TLS certificate store alone is tens of MB) usually land after
        # the first trim and would otherwise stay resident until the 5-minute one
        self.root.after(60000, _trim_working_set)

        # First launch: a Windows tray notification points to the settings icon.
        if self._first_run:
            save_config(self.cfg)          # mark as "seen" for next launches
            self.root.after(2500, self._first_run_notify)

        # One-time card explaining the connection (ping) monitor. Existing
        # users see it too — the monitor arrived default-on in v2.15 without
        # an explanation. Someone who already switched it off in Settings
        # has made their choice, so mark it seen silently instead.
        self._conn_notice_win = None
        if not self.cfg.get('conn_notice_seen'):
            if not self.cfg.get('conn_monitor', True):
                self._set('conn_notice_seen', True)
            else:
                # on first launch let the tray notification land first
                self.root.after(6000 if self._first_run else 2500,
                                self._show_conn_notice)

    def _first_run_notify(self):
        try:
            if getattr(self, '_tray', None):
                self._tray.notify(HINTS.get(self.lang, HINTS['en']),
                                  DISPLAY_NAME)
        except Exception as _swallowed:
            _note('Widget._first_run_notify', _swallowed)

    def _show_conn_notice(self):
        """One-time card above the taskbar explaining the ping monitor, with
        Keep / Turn off. Shown once (conn_notice_seen), existing users
        included; topmost but never steals focus, stays until they choose."""
        try:
            if self.cfg.get('conn_notice_seen'):
                return
            if not self.cfg.get('conn_monitor', True):
                self._set('conn_notice_seen', True)   # opted out meanwhile
                return
            if self._conn_notice_win is not None:
                return
            T = CUST_THEME
            L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])

            def g(key):
                return L.get(key) or CUST_LABELS['en'].get(key, key)

            win = tk.Toplevel(self.root)
            self._conn_notice_win = win
            win.withdraw()                 # placed + faded in below, no flash
            win.overrideredirect(True)     # no taskbar/Alt-Tab entry, no focus steal
            win.attributes('-topmost', True)
            win.configure(bg=T['line'])
            _pill_register(win)            # its buttons are drawn as pills
            outer = tk.Frame(win, bg=T['line'])
            outer.pack(fill='both', expand=True)
            inner = tk.Frame(outer, bg=T['panel'])
            inner.pack(fill='both', expand=True, padx=1, pady=1)
            # header: icon + title/subtitle
            head = tk.Frame(inner, bg=T['panel'])
            head.pack(fill='x', padx=16, pady=(14, 6))
            try:
                img = tk.PhotoImage(file=os.path.join(ICON_DIR, 'net.png'))
                win._icon_img = img        # keep a reference
                tk.Label(head, image=img, bg=T['panel']).pack(side='left', padx=(0, 10))
            except Exception as _swallowed:
                _note('Widget._show_conn_notice.icon', _swallowed)
            titles = tk.Frame(head, bg=T['panel']); titles.pack(side='left')
            tk.Label(titles, text=g('cn_notice_title'), fg=T['text'], bg=T['panel'],
                     font=('Segoe UI', 11, 'bold')).pack(anchor='w')
            tk.Label(titles, text=g('cn_notice_sub'), fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 8)).pack(anchor='w')
            tk.Label(inner, text=g('cn_notice_body'), fg='#c9d6e8', bg=T['panel'],
                     font=('Segoe UI', 9), justify='left', wraplength=344).pack(
                         anchor='w', padx=16, pady=(0, 10))
            # live line: pulsing dot + current ping / loss from the monitor
            live = tk.Frame(inner, bg=T['bg'])
            live.pack(fill='x', padx=16, pady=(0, 12))
            dot = tk.Label(live, text='●', fg=T['green'], bg=T['bg'],
                           font=('Segoe UI', 9))
            dot.pack(side='left', padx=(10, 6), pady=6)
            live_lbl = tk.Label(live, text='', fg=T['muted'], bg=T['bg'],
                                font=('Segoe UI', 9))
            live_lbl.pack(side='left', pady=6)
            # buttons: pill labels, like the settings window footer
            btns = tk.Frame(inner, bg=T['panel'])
            btns.pack(fill='x', padx=16, pady=(0, 6))
            keep = tk.Label(btns, text=g('cn_notice_keep'), fg='white', bg='#1f6feb',
                            font=('Segoe UI', 10, 'bold'), padx=18, pady=8,
                            cursor='hand2')
            off = tk.Label(btns, text=g('cn_notice_off'), fg=T['text'], bg='#1c2431',
                           font=('Segoe UI', 10), padx=18, pady=8, cursor='hand2')
            # equal pill widths: pad the narrower button up to the wider one
            win.update_idletasks()
            kw, ow = keep.winfo_reqwidth(), off.winfo_reqwidth()
            if kw != ow:
                narrow, diff = (keep, ow - kw) if kw < ow else (off, kw - ow)
                narrow.configure(padx=18 + diff // 2)
            keep.pack(side='left', expand=True)
            off.pack(side='left', expand=True)
            tk.Label(inner, text=g('cn_notice_note'), fg=T['muted'], bg=T['panel'],
                     font=('Segoe UI', 8), justify='center', wraplength=344).pack(
                         fill='x', padx=16, pady=(2, 12))

            state = {'timer': None, 'tick': 0}

            def refresh():
                if not win.winfo_exists():
                    return
                state['tick'] += 1
                dot.config(fg=T['green'] if state['tick'] % 2 else '#1d5c2e')
                if state['tick'] % 2 == 1:      # data every ~1.5 s
                    cm = getattr(self, '_conn', None)
                    if cm is not None and cm.ping_ms is not None:
                        txt = f"{g('cn_notice_live')} {cm.ping_ms:.0f} ms"
                        if cm.loss_pct is not None:
                            txt += ' · ' + g('cn_notice_loss').replace(
                                '{p}', f'{cm.loss_pct:.0f}')
                    else:
                        txt = f"{g('cn_notice_live')} —"
                    live_lbl.config(text=txt)
                state['timer'] = win.after(750, refresh)

            def choose(on):
                try:
                    self._set_conn_monitor(on)
                    self._set('conn_notice_seen', True)
                except Exception as _swallowed:
                    _note('Widget._show_conn_notice.choose', _swallowed)
                if state['timer'] is not None:
                    try:
                        win.after_cancel(state['timer'])
                    except Exception:
                        pass
                self._conn_notice_win = None
                win.destroy()

            keep.bind('<Button-1>', lambda e: choose(True))
            off.bind('<Button-1>', lambda e: choose(False))
            keep.bind('<Enter>', lambda e: keep.config(bg='#2b7fff'))
            keep.bind('<Leave>', lambda e: keep.config(bg='#1f6feb'))
            off.bind('<Enter>', lambda e: off.config(bg='#232d3f'))
            off.bind('<Leave>', lambda e: off.config(bg='#1c2431'))
            refresh()

            # position: above the taskbar, next to the widget, clamped on screen
            win.update_idletasks()
            w = max(380, win.winfo_reqwidth())
            h = win.winfo_reqheight()
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            x = min(max(8, self.root.winfo_x()), max(8, sw - w - 8))
            y = self.root.winfo_y() - h - 12
            if y < 8:      # taskbar at the top: card goes below the widget
                y = self.root.winfo_y() + self.root.winfo_height() + 12
            y = min(max(8, y), max(8, sh - h - 8))

            # rise-in animation: slide up 24 px while fading in
            steps = 12

            def rise(i=0):
                if not win.winfo_exists():
                    return
                t = i / steps
                win.geometry(f'{w}x{h}+{x}+{y + int(24 * (1 - t) ** 2)}')
                try:
                    win.attributes('-alpha', 0.15 + 0.85 * t)
                except Exception:
                    pass
                if i == 0:
                    win.deiconify()
                if i < steps:
                    win.after(16, rise, i + 1)

            rise()
        except Exception as _swallowed:
            _note('Widget._show_conn_notice', _swallowed)
            self._conn_notice_win = None

    # ── adaptive chroma key ────────────────────────────────────────────
    def _adapt_key_color(self):
        """Sample the taskbar colour behind the widget and use it as the
        chroma key. Anti-aliased fringes of icons/text then blend toward the
        REAL background instead of near-black, so no dark boxes appear on
        light taskbars. Re-run whenever the widget moves."""
        if not self.cfg.get('transparent_bg'):
            return
        try:
            from PIL import ImageGrab
            x, y = self._bar_screen_xy()   # real coords, valid while docked
            self.root.withdraw()
            self.root.update_idletasks()
            w = max(60, self.root.winfo_width())
            h = max(20, self.root.winfo_height())
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            img = img.resize((24, 8))
            # getdata() is deprecated in Pillow 13 and goes away in 14
            flat = getattr(img, 'get_flattened_data', None)
            px = [p[:3] for p in (flat() if flat else img.getdata())]
            # Most-common colour = the taskbar surface behind us; this is what
            # made the numbers look clean. Ignores dark icon/text outliers that
            # an average would smear into a dark halo.
            from collections import Counter
            (r, g, b), _ = Counter(px).most_common(1)[0]
            # nudge one channel so the key is unlikely to collide with real
            # pixel values inside the icons/text
            b = b + 1 if b < 255 else b - 1
            new_key = f'#{r:02x}{g:02x}{b:02x}'
            old = getattr(self, '_adaptive_key', None)
            # tolerance: skip the (expensive) rebuild if the sampled colour
            # is within ±6 per channel of the current key
            def _close(c1, c2):
                if not c1 or not c2: return False
                try:
                    a = [int(c1[i:i+2], 16) for i in (1, 3, 5)]
                    bch = [int(c2[i:i+2], 16) for i in (1, 3, 5)]
                    return all(abs(x - y) <= 6 for x, y in zip(a, bch))
                except Exception as _swallowed:
                    _note('Widget._adapt_key_color._close', _swallowed)
                    return False
            if not _close(new_key, old):
                self._adaptive_key = new_key
                self._apply_bg_mode()
                self._build_ui()       # recreate children with the new bg
                self._position()
        except Exception as _swallowed:
            _note('Widget._adapt_key_color', _swallowed)
        finally:
            try: self.root.deiconify()
            except Exception as _swallowed: _note('Widget._adapt_key_color', _swallowed)

    # ── background mode (transparent vs. dark translucent) ─────────────
    def _apply_bg_mode(self):
        if self.cfg.get('transparent_bg'):
            # True transparency via chroma-key; only icons/numbers show.
            # Anti-aliased pixels in icons/text blend toward the key colour,
            # so the key must MATCH the taskbar behind us — otherwise dark
            # "boxes" appear around everything on light taskbars. We sample
            # the actual taskbar colour and use it as the key (adaptive).
            self.bg = getattr(self, '_adaptive_key', None) or TRANSPARENT
            self.root.configure(bg=self.bg)
            self.root.attributes('-transparentcolor', self.bg)
            self.root.attributes('-alpha', 1.0)
        else:
            # dark translucent bar — fully clickable everywhere.
            self.bg = BG
            self.root.configure(bg=self.bg)
            try:
                self.root.attributes('-transparentcolor', '')
            except Exception as _swallowed:
                _note('Widget._apply_bg_mode', _swallowed)
            self.root.attributes('-alpha', self.cfg['opacity'])

    def _toggle_transparent(self):
        self._set('transparent_bg', not self.cfg.get('transparent_bg'))
        self._apply_bg_mode()
        self._pending_rebuild = True

    # ── System-tray icon (settings live here) ──────────────────────────
    def _ui(self, fn):
        """Run fn on the Tk thread (tray callbacks fire on another thread)."""
        try:
            self.root.after(0, fn)
        except Exception as _swallowed:
            _note('Widget._ui', _swallowed)

    # action helpers (always run on Tk thread)
    def _act_metric(self, key):
        keys = ('show_cpu','show_ram','show_net','show_disk','show_batt','show_gpu','show_weather','show_power','show_wifi')
        if self.cfg.get(key) and not any(self.cfg.get(o) for o in keys if o != key):
            return
        self._set(key, not self.cfg.get(key)); self._rebuild()
        if key == 'show_gpu' and self.cfg.get('show_gpu'):
            self._ensure_gpu_thread()
        if key == 'show_weather' and self.cfg.get('show_weather'):
            self._ensure_weather_thread()

    def _act_weather_unit(self, unit):
        self._set('weather_unit', unit)
        self._weather_dirty = True          # trigger a fast refetch

    def open_color_picker(self):
        """Show the screen colour picker (hotkey or Tools tab)."""
        try:
            if getattr(self, '_picker', None) is None:
                self._picker = ColorPicker(self)
            self._picker.open()
        except Exception as _swallowed:
            _note('Widget.open_color_picker', _swallowed)

    def do_always_on_top(self):
        """Pin/unpin whatever window is in front."""
        L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
        try:
            mine = (self.root.winfo_id(),)
        except Exception:
            mine = ()
        res = toggle_always_on_top(skip_hwnds=mine)
        if res is None:
            return
        title, pinned = res
        if pinned is None:
            self._toast(L.get('aot_denied', 'That window cannot be pinned'))
            return
        msg = L.get('aot_pinned' if pinned else 'aot_unpinned', '')
        if title:
            msg += '  —  ' + title[:44]
        self._toast(('📌  ' if pinned else '') + msg)

    def _act_set_data_cap(self, parent=None):
        """Ask for a monthly data limit in GB (0 = off).

        Returns the new value on change, else None so the caller knows
        whether to redraw.
        """
        try:
            from tkinter import simpledialog
            L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
            cur = self.cfg.get('data_cap_gb') or 0
            v = simpledialog.askstring(L.get('usage_cap', 'Monthly limit'),
                                       L.get('usage_cap_ask', 'Monthly limit in GB (0 = off):'),
                                       initialvalue=str(cur),
                                       parent=parent or self.root)
            if v is None:
                return None
            gb = float(str(v).strip().replace(',', '.') or 0)
            if gb < 0:
                gb = 0
            self._set('data_cap_gb', gb)
            self._alert_fired['data'] = False   # a new limit re-arms the warning
            return gb
        except (ValueError, TypeError):
            return None
        except Exception as _swallowed:
            _note('Widget._act_set_data_cap', _swallowed)
            return None

    def _act_set_city(self, parent=None, title=None, prompt=None):
        """Prompt for a weather city (empty = auto-locate by IP). Returns the
        new value (stripped) on change, or None if the user cancelled/left it
        unchanged — lets the caller refresh its own display without polling."""
        try:
            from tkinter import simpledialog
            city = simpledialog.askstring(
                title or self.t('setcity'),
                prompt or (self.t('setcity') + '  (' + CUST_LABELS.get(
                    self.lang, CUST_LABELS['en']).get('weather_city_hint', '') + ')'),
                initialvalue=self.cfg.get('weather_city', ''),
                parent=parent or self.root)
            if city is None:
                return None
            city = city.strip()
            self._set('weather_city', city)
            self._weather_dirty = True
            self._ensure_weather_thread()
            return city
        except Exception as _swallowed:
            _note('Widget._act_set_city', _swallowed)
            return None

    def _act_set_rebuild(self, key, val):
        self._set(key, val); self._rebuild()


    def _act_toggle(self, key):
        self._set(key, not self.cfg.get(key)); self._rebuild()

    def _act_reposition(self):
        """Snap back to the default spot (handy after a stray drag)."""
        self.cfg['free_pos'] = False
        self.cfg['pos_x'] = 0
        self.cfg['pos_y'] = 0
        self.cfg['align'] = 'left'
        save_config(self.cfg)
        self._position()

    def _act_lock(self):
        self._set('locked', not self.cfg.get('locked'))

    def _act_opacity(self, v):
        self._set('opacity', v)
        if not self.cfg.get('transparent_bg'):
            self.root.attributes('-alpha', v)

    def _act_interval(self, v):
        self._set('interval', v)

    def _act_language(self, code):
        self.lang = code; self._set('language', code)
        if getattr(self, '_tray', None):
            try:
                self._tray.menu = self._tray_menu()
                self._tray.update_menu()
            except Exception as _swallowed:
                _note('Widget._act_language', _swallowed)

    def _act_transparent(self):
        self._toggle_transparent(); self._rebuild()

    def _act_bg(self, transparent, opacity=None):
        self._set('transparent_bg', transparent)
        if opacity is not None:
            self._set('opacity', opacity)
        self._apply_bg_mode()
        self._rebuild()

    def _act_quit(self):
        self._user_quit = True   # deliberate exit — see run()'s watchdog
        self._shutdown()

    def _start_conn_monitor(self):
        try:
            self._conn = _ConnMonitor(CONFIG_DIR)
            self._conn.start()
        except Exception as _swallowed:
            _note('Widget._start_conn_monitor', _swallowed)
            self._conn = None

    def _set_conn_monitor(self, on):
        """Settings → History: turn the connection monitor on or off."""
        self._set('conn_monitor', bool(on))
        if on and self._conn is None:
            self._start_conn_monitor()
        elif not on and self._conn is not None:
            c, self._conn = self._conn, None
            c.stop()

    def _check_runtime_files(self):
        """Relaunch if our unpacked files have been deleted underneath us.

        The single-file (portable) build unpacks itself into %TEMP%\\_MEI…
        and runs from there for as long as the PC stays on. Storage Sense,
        Disk Cleanup and "temp cleaner" tools delete what isn't locked in
        there - icons, modules not imported yet - and the app then breaks
        piece by piece (no icons after a settings change, no tray menu, no
        weather). A fresh start unpacks a complete copy, so as soon as a
        sentinel file is missing, quit cleanly and let run() start us again.
        The installed and Store builds run from their own folder and never
        need this."""
        if not _is_onefile():
            return
        base = sys._MEIPASS
        sentinels = (os.path.join(ICON_DIR, 'cpu.png'),
                     os.path.join(ICON_DIR, 'tray.png'),
                     os.path.join(base, 'base_library.zip'),
                     os.path.join(base, 'PIL'))
        missing = [s for s in sentinels if not os.path.exists(s)]
        if not missing:
            return
        # A relaunch unpacks a complete copy; if files are missing within two
        # minutes of one, restarting again won't help - never loop.
        if '--relaunch' in sys.argv[1:] and time.monotonic() - _START_MONO < 120:
            if not getattr(self, '_heal_given_up', False):
                self._heal_given_up = True
                _log(f'runtime files missing from {base} right after start - not relaunching again')
            return
        _log(f'runtime files deleted from {base} ({len(missing)} missing) - relaunching')
        self._shutdown()

    def _shutdown(self):
        """Stop the background work, save, and end the main loop. run() then
        relaunches us unless _user_quit is set."""
        self._shutting_down = True
        conn = getattr(self, '_conn', None)
        if conn is not None:
            try:
                conn.stop()
                # let it write the last minute and any open outage; a probe
                # in flight can take up to ~2 s (two 1 s timeouts)
                conn.join(timeout=2.5)
            except Exception as _swallowed:
                _note('Widget._shutdown', _swallowed)
        try:
            self._history.stop()
        except Exception as _swallowed:
            _note('Widget._shutdown', _swallowed)
        try:
            if self._hotkeys:
                self._hotkeys.stop()
        except Exception as _swallowed:
            _note('Widget._shutdown', _swallowed)
        try:
            self._net.stop()
        except Exception as _swallowed:
            _note('Widget._shutdown', _swallowed)
        try:
            if getattr(self, '_tray', None):
                self._tray.stop()
        except Exception as _swallowed:
            _note('Widget._shutdown', _swallowed)
        self.root.destroy()

    def _setup_tray(self):
        try:
            import pystray
            from PIL import Image
        except Exception as _swallowed:
            _note('Widget._setup_tray', _swallowed)
            return
        try:
            img = Image.open(os.path.join(_base_dir(), 'icons', 'tray.png'))
        except Exception:
            try:
                img = Image.open(os.path.join(_base_dir(), 'app.ico'))
            except Exception:
                img = Image.new('RGBA', (32, 32), (47, 129, 247, 255))
        self._pystray = pystray
        self._tray = pystray.Icon(APP_NAME, img, DISPLAY_NAME, self._tray_menu())
        self._tray_last_val = None
        threading.Thread(target=self._tray.run, daemon=True).start()

    def _update_tray_cpu(self, cpu):
        """Keep the tray icon's hover tooltip showing live CPU% — Windows
        pops that text up natively when the mouse sits over the icon, so
        no hover-detection code is needed here. The icon image itself stays
        the static PulseDeck logo; only the tooltip string changes.

        The tray belongs to the taskbar's own surface, so — unlike the
        floating bar — it stays visible even when Start/Search/Notification
        Center are open (those sit in a shell z-band above ordinary
        always-on-top windows; nothing painted by a regular app can beat
        that, the tray is the one spot that isn't affected)."""
        if not getattr(self, '_tray', None):
            return
        v = int(round(cpu))
        if v == self._tray_last_val:
            return
        self._tray_last_val = v
        try:
            self._tray.title = f'{DISPLAY_NAME} — CPU {v}%'
        except Exception as _swallowed:
            _note('Widget._update_tray_cpu', _swallowed)

    def _check_data_cap(self):
        """Warn once at 80% and again at 100% of the monthly data limit.

        Deliberately NOT gated behind the general performance-alerts
        toggle: setting a limit is itself the opt-in, and someone who
        typed a cap expects to hear about it.
        """
        cap = float(self.cfg.get('data_cap_gb') or 0)
        if cap <= 0:
            return
        try:
            up, dn = self._usage.month()
        except Exception as _swallowed:
            _note('Widget._check_data_cap', _swallowed)
            return
        pct = (up + dn) / (1024.0 ** 3) / cap * 100.0
        lvl = self._alert_fired.get('data') or 0
        if pct < 70:                      # re-arm (also covers a new month)
            self._alert_fired['data'] = 0
            return
        for th in (100, 80):
            if pct >= th > lvl:
                self._alert_fired['data'] = th
                L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
                body = L.get('usage_alert_b', '{pct}% of your {cap} GB monthly limit used')
                body = body.replace('{pct}', f'{pct:.0f}').replace('{cap}', f'{cap:g}')
                if getattr(self, '_tray', None):
                    try:
                        self._tray.notify(body, L.get('usage_alert_t', 'Data limit'))
                    except Exception as _swallowed:
                        _note('Widget._check_data_cap', _swallowed)
                break

    def _perf_alert(self, key, above, fire_at, clear_at, title, body):
        """Fire a Windows toast once when `above` crosses `fire_at`, then
        re-arm only once it drops back under `clear_at` — the same
        armed/fired + hysteresis shape as the quake alerts, so a value
        sitting right at the line doesn't toast every tick."""
        if not self.cfg.get('perf_alerts_on'):
            return
        fired = self._alert_fired[key]
        if not fired and above >= fire_at:
            self._alert_fired[key] = True
            if getattr(self, '_tray', None):
                try:
                    self._tray.notify(body, title)
                except Exception as _swallowed:
                    _note('Widget._perf_alert', _swallowed)
        elif fired and above < clear_at:
            self._alert_fired[key] = False

    def _tray_menu(self):
        # Only the hybrid menu below is shown; the per-setting submenus that
        # used to live here moved into the Customize window.
        from pystray import Menu, MenuItem as MI
        t = self.t

        # ── Hybrid tray menu: Customize… + quick toggles + system items ──
        L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
        return Menu(
            MI(lambda it: '⬆  ' + UPDATE_LABEL.get(self.lang, UPDATE_LABEL['en'])
                          + (f'  v{self._update_tag}' if self._update_tag else ''),
               lambda i, it: self._ui(self._open_releases),
               visible=lambda it: bool(getattr(self, '_update_tag', None))),
            MI('🎨  ' + L['title'].split('—')[-1].strip() + '…',
               lambda i, it: self._ui(self._open_customize),
               default=True),
            Menu.SEPARATOR,
            # quick toggles that users hit often:
            MI(LOCK_LABEL.get(self.lang, LOCK_LABEL['en']),
               lambda i, it: self._ui(self._act_lock),
               checked=lambda it: bool(self.cfg.get('locked'))),
            Menu.SEPARATOR,
            MI('\U0001F49C  ' + DONATE_LABEL.get(self.lang, DONATE_LABEL['en']),
               lambda i, it: self._ui(self._show_donate)),
            MI(f'{APP_NAME} v{VERSION}', None, enabled=False),
            MI(t('close'), lambda i, it: self._ui(self._act_quit)),
        )

    def _open_customize(self, tab=None):
        """Open the customize window. Only one instance at a time."""
        try:
            if getattr(self, '_customize', None) is not None:
                try:
                    self._customize._win.lift(); self._customize._win.focus_force()
                    if tab:
                        self._customize.show_tab(tab)
                    return
                except Exception:
                    self._customize = None
            self._customize = CustomizeWindow(self)
            if tab:
                self._customize.show_tab(tab)
        except Exception:
            import traceback as _tb
            _tb.print_exc()

    # ── Pomodoro (Tools) ───────────────────────────────────────────────
    def pomo_remaining(self):
        p = self._pomo
        if p['running'] and p['deadline'] is not None:
            return max(0.0, p['deadline'] - time.monotonic())
        return float(p['left'])

    def pomo_toggle(self):
        """Start / pause / resume. Starting shows the bar cell."""
        p = self._pomo
        if p['running']:
            p['left'] = self.pomo_remaining()
            p['running'] = False
            p['deadline'] = None
        else:
            if p['left'] <= 0:
                p['left'] = (p['focus_min'] if p['phase'] == 'focus'
                             else p['break_min']) * 60
            p['deadline'] = time.monotonic() + p['left']
            p['running'] = True
            if not p['active']:
                p['active'] = True
                self._rebuild()         # bar cell appears
        self._pomo_paint()

    def pomo_reset(self):
        p = self._pomo
        was_active = p['active']
        p.update(phase='focus', left=p['focus_min'] * 60, deadline=None,
                 running=False, active=False)
        if was_active:
            self._rebuild()             # bar cell goes away
        self._pomo_paint()

    def pomo_set_focus(self, minutes):
        p = self._pomo
        if p['running']:
            return
        p['focus_min'] = minutes
        if p['phase'] == 'focus':
            p['left'] = minutes * 60
        self._pomo_paint()

    def _pomo_paint(self):
        lbl = getattr(self, 'lbl_pomo', None)
        if lbl is None:
            return
        try:
            left = int(round(self.pomo_remaining()))
            lbl.config(text=f'{left // 60:02d}:{left % 60:02d}',
                       fg=('#3fb950' if self._pomo['phase'] == 'break'
                           else '#f85149') if self._pomo['running']
                       else '#8a9cba')
        except Exception as _swallowed:
            _note('Widget._pomo_paint', _swallowed)

    def _pomo_notify(self, body):
        L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
        if getattr(self, '_tray', None):
            try:
                self._tray.notify(body, L.get('t_pomodoro', 'Pomodoro'))
            except Exception as _swallowed:
                _note('Widget._pomo_notify', _swallowed)
        try:
            ctypes.windll.user32.MessageBeep(0x40)
        except Exception:
            pass
        self._toast('🍅  ' + body, ms=4000)

    def _pomo_tick(self):
        """Called from the update tick: phase transitions + bar countdown."""
        p = getattr(self, '_pomo', None)
        if not p or not p['active']:
            return
        if p['running'] and self.pomo_remaining() <= 0:
            L = CUST_LABELS.get(self.lang, CUST_LABELS['en'])
            if p['phase'] == 'focus':
                p['phase'] = 'break'
                p['left'] = p['break_min'] * 60
                p['deadline'] = time.monotonic() + p['left']
                self._pomo_notify(L.get('pomo_done_focus',
                                        'Focus done — break time!'))
            else:
                p.update(phase='focus', left=p['focus_min'] * 60,
                         deadline=None, running=False, active=False)
                self._pomo_notify(L.get('pomo_done_break',
                                        'Break over — another round?'))
                self._rebuild()         # bar cell goes away
                return
        self._pomo_paint()

    # ── GPU background polling (PDH) ───────────────────────────────────
    def _ensure_gpu_thread(self):
        if self.cfg.get('show_gpu') and not self._gpu_running:
            self._gpu_running = True
            threading.Thread(target=self._gpu_loop, daemon=True).start()

    def _gpu_loop(self):
        if self._gpu_counter is None:
            self._gpu_counter = GpuCounter()
        while self.cfg.get('show_gpu'):
            try:
                self._gpu, self._gpu_mem, _vram_limit = self._gpu_counter.read()
                if _vram_limit and _vram_limit > 0:
                    self._vram_total = _vram_limit
            except Exception:
                self._gpu, self._gpu_mem = None, None
            time.sleep(1)
        self._gpu_running = False

    def _history_sample(self):
        """(cpu, ram, gpu) for the history sampler.

        CPU is reused from the update tick's own reading rather than
        sampled again here: two callers of psutil.cpu_percent(interval=None)
        share one global baseline, so each would get the load since the
        OTHER one asked — both wrong.
        """
        # The sampler thread starts during __init__, before _hist exists, so
        # its first sample must tolerate the attribute not being there yet
        # (the new diagnostics log caught this race on its first run).
        hist = getattr(self, '_hist', None)
        cpu = hist['cpu'][-1] if hist and hist['cpu'] else None
        try:
            ram = psutil.virtual_memory().percent
        except Exception:
            ram = None
        return (cpu, ram, self._gpu)

    # ── Weather background polling ─────────────────────────────────────
    def _ensure_weather_thread(self):
        if self.cfg.get('show_weather') and not self._weather_running:
            self._weather_running = True
            threading.Thread(target=self._weather_loop, daemon=True).start()

    def _weather_loop(self):
        while self.cfg.get('show_weather'):
            try:
                self._weather = fetch_weather(self.cfg.get('weather_unit', 'C'),
                                              self.cfg.get('weather_city', ''),
                                              self.lang)
            except Exception as _swallowed:
                # Network/API blip — keep the loop alive so we retry next cycle.
                _note('Widget._weather_loop', _swallowed)
            self._weather_dirty = False
            # refresh every ~20 min, but wake early if unit/city changed
            for _ in range(120):
                if not self.cfg.get('show_weather') or self._weather_dirty:
                    break
                time.sleep(10)
        self._weather_running = False


    def _welcome(self):
        """First-run clickable banner — tapping it reliably opens the menu."""
        win = tk.Toplevel(self.root); win.overrideredirect(True)
        win.attributes('-topmost', True); win.configure(bg='#1f6feb')
        lbl = tk.Label(win, text='💡  ' + HINTS.get(self.lang, HINTS['en']),
                       fg='white', bg='#1f6feb', font=('Segoe UI', 10, 'bold'),
                       padx=16, pady=10, cursor='hand2')
        lbl.pack()
        win.update_idletasks()
        win.geometry(f'+{self.root.winfo_x()}+{max(0, self.root.winfo_y()-46)}')

        def open_settings(_e=None):
            x = win.winfo_x() + 10
            y = win.winfo_y()
            win.destroy()
            self.root.after(60, lambda: self._popup_menu(x, y))

        lbl.bind('<Button-1>', open_settings)
        win.bind('<Button-1>', open_settings)
        win.after(8000, lambda: win.winfo_exists() and win.destroy())

    def t(self, key):
        """Translate a key into the current language (fallback English)."""
        return T.get(self.lang, T['en']).get(key, T['en'].get(key, key))

    def tip(self, key):
        """Translate a tooltip-body string for the current language."""
        return TIP.get(self.lang, TIP['en']).get(key, TIP['en'].get(key, key))

    def _load_menu_icons(self):
        """Load the 16px menu icons once; return name->PhotoImage dict."""
        icons = {}
        mdir = os.path.join(ICON_DIR, 'menu')
        for name in ('metrics','position','size','opacity','clock','globe',
                     'refresh','fullscreen','power','language','info','close','heart'):
            try:
                icons[name] = tk.PhotoImage(file=os.path.join(mdir, name + '.png'))
            except Exception:
                icons[name] = None
        return icons

    def _load_wx_icons(self):
        """name->PhotoImage dict for the weather glyphs, with the SAME
        chroma-key edge treatment as every other bar icon (binary alpha +
        1px erode). A raw PhotoImage keeps antialiased semi-transparent
        edges that Tk blends against the near-black key colour — which the
        key never matches, so a dark fringe ringed the glyph on the bar.
        Loaded from _build_ui (after self.bg is known) and re-loaded on every
        rebuild so an adaptive-key change re-treats them too."""
        icons = {}
        for name in ('wx_clear','wx_partly','wx_cloudy','wx_fog','wx_rain','wx_snow','wx_storm'):
            try:
                icons[name] = self._matte_icon(os.path.join(ICON_DIR, name + '.png'))
            except Exception:
                icons[name] = None
        return icons

    def _bind_events(self):
        """Bind drag on the bar window AND every bar child — but NEVER on
        Toplevel children (Customize window, popups, tooltips). Binding
        those made every click inside an open dialog start dragging the
        bar, which then stuck to the cursor and 'froze' the dialog."""
        def bind_all(w):
            w.bind('<Button-1>', self._drag_start)
            w.bind('<B1-Motion>', self._drag_move)
            w.bind('<ButtonRelease-1>', self._drag_end)
            for child in w.winfo_children():
                if isinstance(child, tk.Toplevel):
                    continue   # dialogs manage their own input
                bind_all(child)
        # bind the root's handlers manually (root itself is fine), then
        # recurse only into non-Toplevel children
        self.root.bind('<Button-1>', self._drag_start)
        self.root.bind('<B1-Motion>', self._drag_move)
        self.root.bind('<ButtonRelease-1>', self._drag_end)
        for child in self.root.winfo_children():
            if isinstance(child, tk.Toplevel):
                continue
            bind_all(child)

    # ── positioning ───────────────────────────────────────────────────
    def _position(self):
        wa_bottom, taskbar_h, screen_w = get_taskbar_info()
        screen_h = wa_bottom + taskbar_h
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        h = self.root.winfo_reqheight()
        on_tb = self.cfg.get('on_taskbar')
        # Lowest allowed top-y. In 'on taskbar' mode the widget may sit inside
        # the taskbar band (kept on top by an aggressive re-assert loop). In
        # 'above' mode it must NEVER enter the band — on Win11 the taskbar's
        # XAML surface paints over any window there, making it vanish.
        max_y = (screen_h - h) if on_tb else max(0, wa_bottom - h - 1)
        if self.cfg.get('free_pos'):
            # custom position from dragging
            x = min(max(0, int(self.cfg.get('pos_x', 0))), max(0, screen_w - w))
            if on_tb:
                # X stays where the user dragged it, but Y is ALWAYS derived
                # from the live taskbar band: a stored Y can be stale — saved
                # under a different DPI-virtualization space (portable config
                # travelling between builds) or while the shell was mid-
                # restart — and would strand the bar mid-screen.
                y = wa_bottom + max(0, (taskbar_h - h) // 2)
            else:
                y = min(max(0, int(self.cfg.get('pos_y', 0))), max(0, max_y))
        else:
            align = self.cfg['align']
            if align == 'center':
                x = (screen_w - w) // 2
            elif align == 'right':
                x = screen_w - w - 8
            else:
                x = 4
            if on_tb:
                # sit ON the taskbar, vertically centred in its band
                y = wa_bottom + max(0, (taskbar_h - h) // 2)
            else:
                # float just ABOVE the taskbar — always visible, any layout
                y = max(0, wa_bottom - h - 1)
        self._set_bar_pos(x, y)
        # keep the colour key alive after any resize (Windows quirk)
        if self.cfg.get('transparent_bg'):
            try:
                self.root.attributes('-transparentcolor', self.bg)
            except Exception as _swallowed:
                _note('Widget._position', _swallowed)

    # ── icon loader ───────────────────────────────────────────────────
    def _matte_icon(self, path):
        """Load an icon pre-blended ("matted") onto the chroma-key colour.

        The old treatment hard-thresholded the alpha to binary, which kept
        the keyed edges fringe-free but turned every anti-aliased curve into
        a staircase. Since the key is ADAPTIVE (sampled from the real taskbar
        pixels behind the widget — see _adapt_key_color), we can do better:
        composite the icon over the key colour so edge pixels become opaque
        but pre-blended toward what is actually behind them. Edges render
        smooth, and any residual fringe is a few RGB units at most (the
        sampling tolerance), invisible in practice. Fully-clear pixels keep
        alpha 0 → they render as the label bg (the exact key) and key out."""
        from PIL import Image, ImageTk
        icon = Image.open(path).convert('RGBA')
        # glass style: icons sit on the pill panel, so matte onto that
        # instead of the chroma key (else a key-coloured halo shows)
        key = getattr(self, '_icon_matte', None) or \
            (self.bg if isinstance(getattr(self, 'bg', None), str) else '')
        if not (key.startswith('#') and len(key) == 7):
            return ImageTk.PhotoImage(icon)
        kr, kg, kb = (int(key[i:i + 2], 16) for i in (1, 3, 5))
        matte = Image.alpha_composite(
            Image.new('RGBA', icon.size, (kr, kg, kb, 255)), icon)
        matte.putalpha(icon.split()[3].point(lambda v: 255 if v >= 8 else 0))
        return ImageTk.PhotoImage(matte)

    def _icon(self, name):
        path = os.path.join(ICON_DIR, name)
        try:
            img = self._matte_icon(path)
        except Exception:
            img = None
        if img is None:
            try: img = tk.PhotoImage(file=path)
            except Exception as _swallowed: _note('Widget._icon', _swallowed); return   # never let a missing icon crash the widget
        self._imgs.append(img)
        tk.Label(self.root, image=img, bg=self.bg, bd=0).pack(side='left', padx=(2, 0))

    def _rebuild(self, _attempts=0):
        """Rebuild the UI safely (deferred until any menu grab is gone)."""
        _trace(f'_rebuild ENTER (attempts={_attempts}, rebuilding={getattr(self, "_rebuilding", False)})')
        # re-entrancy guard: silently drop overlapping calls
        if getattr(self, '_rebuilding', False):
            _trace('  -> re-entry blocked')
            return
        try:
            gc = self.root.grab_current()
            if gc is not None and _attempts < 40:
                _trace(f'  -> grab={gc}, deferring')
                self.root.after(50, lambda: self._rebuild(_attempts + 1))
                return
        except Exception as e:
            _log(f'  -> grab check EXC: {e}')
        self._rebuilding = True
        try:
            jid = getattr(self, '_pending_rebuild_after', None)
            if jid:
                try: self.root.after_cancel(jid)
                except Exception as _swallowed: _note('Widget._rebuild', _swallowed)
                self._pending_rebuild_after = None
        except Exception as _swallowed:
            _note('Widget._rebuild', _swallowed)
        _trace('rebuild start')
        try:
            # Re-apply transparent/opacity mode too: Settings Apply only
            # merged cfg + rebuilt, so toggling transparency or opacity
            # there never reached the window (stale alpha/colour key).
            self._apply_bg_mode()
            self._build_ui(); self._position()
            # Re-assert the colour key: after the window resizes, Windows can
            # stop keying out the background and show it as a dark box.
            if self.cfg.get('transparent_bg'):
                try:
                    self.root.attributes('-transparentcolor', self.bg)
                except Exception as _swallowed:
                    _note('Widget._rebuild', _swallowed)
                if not getattr(self, '_adaptive_key', None):
                    # just switched to transparent: sample the taskbar so
                    # anti-aliased fringes blend into the real colour
                    self.root.after(300, self._adapt_key_color)
            _trace('rebuild done')
        except Exception as e:
            _note('Widget._rebuild', e, tb=True)
        finally:
            self._rebuilding = False

    @property
    def theme(self):
        return THEMES.get(self.cfg.get('theme', 'default'), THEMES['default'])

    # ── UI ─────────────────────────────────────────────────────────────
    def _build_ui(self):
        _job = getattr(self, '_hover_poll_job', None)
        if _job:
            try: self.root.after_cancel(_job)
            except Exception: pass
            self._hover_poll_job = None
        self._hover_cell = None
        # Destroy only the bar cells — skip Toplevel children so that any
        # open dialogs (Customize window, donate card, history popup, etc.)
        # survive a rebuild.
        for w in self.root.winfo_children():
            try:
                if isinstance(w, tk.Toplevel): continue
            except Exception as _swallowed:
                _note('Widget._build_ui', _swallowed)
            w.destroy()
        self._imgs = []
        # ── bar style: 'glass' (default) or 'classic' ──
        # Glass v2 is compact and, with transparent_bg on (the default),
        # has NO panel at all: the cells float directly on the taskbar.
        # Their background is the EXACT chroma key, so Windows keys it
        # out completely. (One RGB step off the key was tried for mouse
        # hit-testing, but on acrylic/gradient taskbars the sampled
        # colour never matches what's really behind the bar, so the
        # whole bar showed as a visible box.) Hover/tooltip come from
        # pointer polling, which needs no hit surface; drag/click work
        # on the glyphs, as in classic transparent mode. No separators
        # between cells. Colours adapt to a light
        # taskbar (darker metric/muted tones) so nothing washes out.
        # With transparency off, glass sits in the dark pill panel with
        # the configured opacity instead. Icons matte onto whatever the
        # cells sit on (key or panel) so no halo appears.
        glass = self.cfg.get('bar_style', 'glass') == 'glass'
        self._glass = glass
        glass_clear = glass and bool(self.cfg.get('transparent_bg'))
        self._glass_clear = glass_clear
        panel = CUST_THEME['panel']
        # light taskbar? judge by the adaptive key luminance
        _key = self.bg if isinstance(getattr(self, 'bg', None), str) else ''
        _lum = 0.0
        if _key.startswith('#') and len(_key) == 7:
            _r, _g, _b = (int(_key[i:i + 2], 16) for i in (1, 3, 5))
            _lum = (0.2126 * _r + 0.7152 * _g + 0.0722 * _b) / 255.0
        light_tb = glass_clear and _lum > 0.6
        self._glass_light = light_tb
        def _blend(c1, c2, t):
            return '#' + ''.join(
                f'{round(int(c1[i:i+2], 16) * (1 - t) + int(c2[i:i+2], 16) * t):02x}'
                for i in (1, 3, 5))
        if glass_clear:
            # Exact chroma key: fully keyed out, no visible box even on
            # acrylic/gradient taskbars where no sampled colour matches.
            cell_bg = self.bg
            muted = '#44546e' if light_tb else CUST_THEME['muted']
            line_col = (_blend(_key, '#44546e', 0.45) if light_tb
                        else _blend(_key, '#8a9cba', 0.4))
            hover_bg = _blend(_key, '#000000' if light_tb else '#ffffff', 0.14)
        else:
            cell_bg = panel if glass else self.bg
            muted = CUST_THEME['muted']; line_col = '#2b3648'
            hover_bg = CUST_THEME['bg2']
        self._icon_matte = panel if (glass and not glass_clear) else None
        self._spark_bg = cell_bg if (isinstance(cell_bg, str)
                                     and cell_bg.startswith('#')) else panel
        if light_tb:
            MCOL = {'cpu': '#0969da', 'ram': '#1a7f37', 'gpu': '#8250df',
                    'net': '#bc4c00', 'wifi': '#0969da', 'disk': '#bc4c00',
                    'batt': '#1a7f37', 'power': '#9a6700', 'weather': '#0b7285'}
        else:
            MCOL = {'cpu': '#58a6ff', 'ram': '#3fb950', 'gpu': '#bc8cff',
                    'net': '#ffa657', 'wifi': '#58a6ff', 'disk': '#ffa657',
                    'batt': '#3fb950', 'power': '#ffd64a', 'weather': '#3fc3ff'}
        self._glass_colors = MCOL
        # sparkline width budget: many cells -> narrower, then none
        _vis = sum(1 for k in ('show_cpu', 'show_ram', 'show_gpu', 'show_net',
                               'show_wifi', 'show_disk', 'show_batt',
                               'show_power', 'show_weather')
                   if self.cfg.get(k)) + len(self.cfg.get('disks') or [])
        spark_w = 44 if _vis <= 6 else (34 if _vis <= 8 else 0)
        # (re)load the weather glyphs against the CURRENT chroma key —
        # see _load_wx_icons for why this can't happen in __init__
        self._wx_icons = self._load_wx_icons()
        self._tip_cells = []     # [(frame, kind, extra)] for hover tooltips
        self._disk_lbls = {}     # {drive: label} for per-drive space %
        self._rgb_targets = []   # value labels recolored by RGB animation
        self._sep_labels = []    # separators recolored by RGB animation
        th = self.theme
        big, small = FONT_SCALES[self.cfg['font_scale']]
        vf = ('Consolas', big, 'bold')
        nf = ('Consolas', small, 'bold')
        valcol = th['val']
        vertical = self.cfg.get('orientation') == 'vertical'

        self.lbl_cpu = self.lbl_ram = self.lbl_up = self.lbl_dn = None
        self.lbl_disk_r = self.lbl_disk_w = self.lbl_batt = self.lbl_gpu = None
        self.spark_cpu = self.spark_ram = None
        self.spark_gpu = self.spark_net = None

        # ── helpers (operate on a given parent frame = "cell") ──
        ICON_TEXT = {'cpu.png': 'CPU', 'gpu.png': 'GPU', 'ram.png': 'RAM',
                     'net.png': 'NET', 'disk.png': 'DISK', 'battery.png': 'BAT',
                     'net_wifi.png': 'WIFI'}
        text_mode = self.cfg.get('bar_labels') == 'text'

        def load_icon_img(name):
            """Bar-icon PhotoImage, matted onto the adaptive chroma key for
            smooth anti-aliased edges — same treatment as the standalone
            _icon (see _matte_icon for why this beats binary alpha)."""
            try:
                img = self._matte_icon(os.path.join(ICON_DIR, name))
            except Exception:
                img = tk.PhotoImage(file=os.path.join(ICON_DIR, name))
            self._imgs.append(img)
            return img

        def icon(name, parent):
            # text mode: show a short label instead of the glyph (weather/quake
            # have no sensible text form, so they keep their icon)
            if text_mode and name in ICON_TEXT:
                tk.Label(parent, text=ICON_TEXT[name], fg=th.get('accent', valcol),
                         bg=cell_bg, font=('Consolas', small, 'bold'),
                         padx=2).pack(side='left', padx=(2, 1))
                return None
            try:
                img = load_icon_img(name)
                lbl = tk.Label(parent, image=img, bg=cell_bg, bd=0)
                lbl.pack(side='left', padx=(2, 0))
                return lbl
            except Exception as _swallowed:
                _note('Widget._build_ui.icon', _swallowed)
                return None

        def val(parent, width, color=None):
            # natural width in transparent mode (otherwise the extra space
            # shows the dark taskbar through and looks like a black border)
            kw = dict(text='', fg=(color if glass and color else valcol),
                      bg=cell_bg, font=vf, pady=0, padx=2)
            if not self.cfg.get('transparent_bg'):
                kw['width'] = width
            l = tk.Label(parent, **kw)
            l.pack(side='left'); self._rgb_targets.append(l); return l

        def spark(parent, classic_ok=False):
            # glass always shows sparklines (width permitting); classic
            # keeps the existing opt-in 'sparklines' setting
            if glass:
                if not spark_w:
                    return None
                w = spark_w
            elif classic_ok and self.cfg.get('sparklines'):
                w = 26
            else:
                return None
            c = tk.Canvas(parent, width=w,
                          height=22 if glass else max(14, (self.H if not vertical else 18) - 6),
                          bg=cell_bg, highlightthickness=0, bd=0)
            c.pack(side='left', padx=(1, 2))
            return c

        # metrics container — outer frame stays on the chroma key so the
        # pill's rounded corners key out to transparent on the taskbar
        mc = tk.Frame(self.root, bg=(cell_bg if glass_clear else self.bg))
        mc.pack(side='top', anchor='w')
        if glass and not glass_clear:
            pill_cv = tk.Canvas(mc, bg=self.bg, highlightthickness=0, bd=0)
            pill_cv.place(x=0, y=0, relwidth=1, relheight=1)
            inner = tk.Frame(mc, bg=panel)
            inner.pack(padx=7, pady=2)
            def _draw_pill(_e=None):
                try:
                    w = mc.winfo_width(); h = mc.winfo_height()
                    if w < 8 or h < 8:
                        return
                    r = min(16, h // 2)
                    pill_cv.delete('all')
                    pts = [r, 1, w - r, 1, w - 1, r, w - 1, h - r,
                           w - r, h - 1, r, h - 1, 1, h - r, 1, r]
                    pill_cv.create_polygon(pts, smooth=True, fill=panel,
                                           outline=line_col, width=1)
                except Exception as _swallowed:
                    _note('Widget._build_ui._draw_pill', _swallowed)
            mc.bind('<Configure>', _draw_pill)
            self.root.after_idle(_draw_pill)
        else:
            inner = mc

        cells = []
        def new_cell():
            # glass: internal padding is part of the cell (and its hover
            # hit area) — spacing comes from this, not separators
            f = tk.Frame(inner, bg=cell_bg,
                         padx=5 if glass else 0, pady=2 if glass else 0)
            cells.append(f)
            return f

        cpu_w = 10 if self.cfg.get('cpu_freq') else 4
        ram_w = 9 if self.cfg.get('ram_gb') else 4
        stacked = self.cfg.get('stacked', True)
        self.lbl_cpu_top = self.lbl_ram_top = None

        def stat(icon_name, width, has_top, name=None, color=None):
            """A metric cell. Stacked = detail (e.g. GHz) on top, % below.
            Returns (cell, value_label, top_label_or_None).
            Glass: small muted name (+detail) on top, coloured value below,
            no glyph — the sparkline next to it carries the identity."""
            if glass and name:
                # compact v2 cell: muted "CPU · 4.5 GHz" on top, big
                # coloured value below, natural widths (no fixed boxes,
                # so no empty space) — the sparkline sits right beside it
                f = new_cell()
                col = tk.Frame(f, bg=cell_bg); col.pack(side='left', padx=1, fill='y')
                top = tk.Label(col, text=name, fg=muted, bg=cell_bg,
                               font=('Segoe UI', max(7, small - 3), 'bold'),
                               anchor='w', padx=1, pady=0)
                top.pack(side='top', anchor='w', fill='x')
                v = tk.Label(col, text='', fg=color or valcol, bg=cell_bg,
                             font=('Segoe UI', big + 1, 'bold'),
                             anchor='w', padx=1, pady=0)
                v.pack(side='top', anchor='w', fill='x'); self._rgb_targets.append(v)
                return f, v, (top if has_top else None)
            f = new_cell(); icon(icon_name, f)
            # In transparent mode, an oversize `width=` chunk of the label
            # background gets chroma-keyed → the dark taskbar shows through
            # and looks like a "black border" around the value. Use natural
            # width in transparent mode; keep fixed width only when opaque
            # (so columns align visually).
            use_width = None if self.cfg.get('transparent_bg') else width
            f_lbl = lambda: dict(text='', fg=valcol, bg=cell_bg, font=nf,
                                 anchor='w', padx=2, pady=0,
                                 **({'width': use_width} if use_width else {}))
            if stacked:
                col = tk.Frame(f, bg=cell_bg); col.pack(side='left', padx=2)
                top = None
                if has_top:
                    top = tk.Label(col, **f_lbl())
                    top.pack(side='top', anchor='w'); self._rgb_targets.append(top)
                v = tk.Label(col, **f_lbl())
                v.pack(side='top', anchor='w'); self._rgb_targets.append(v)
                return f, v, top
            return f, val(f, width), None

        sw = 7   # stacked column width fits "4.0 GHz" / "15.1 GB" / "100%"

        # Reset all labels (rebuild may have changed visibility / order)
        self.lbl_cpu = self.lbl_cpu_top = None
        self.lbl_ram = self.lbl_ram_top = None
        self.lbl_gpu = self.lbl_gpu_top = None
        self.lbl_up = self.lbl_dn = None
        self.lbl_disk_r = self.lbl_disk_w = None
        self.lbl_batt = None
        self.lbl_wifi = self.lbl_wifi_top = None
        self.lbl_wx = self.lbl_wx_icon = self.lbl_wx_city = None
        self.lbl_net_icon = None
        self._net_icon_imgs = {}
        self.lbl_power = self.lbl_power_top = None

        # ── cell builders, keyed by cell id ──
        def b_cpu():
            f, self.lbl_cpu, self.lbl_cpu_top = stat(
                'cpu.png', sw if stacked else cpu_w, True,
                name='CPU', color=MCOL['cpu'])
            self.spark_cpu = spark(f, classic_ok=True); self._tip_cells.append((f, 'cpu', None))
        def b_ram():
            f, self.lbl_ram, self.lbl_ram_top = stat(
                'ram.png', sw if stacked else ram_w, True,
                name='RAM', color=MCOL['ram'])
            self.spark_ram = spark(f, classic_ok=True); self._tip_cells.append((f, 'ram', None))
        def b_gpu():
            f, self.lbl_gpu, self.lbl_gpu_top = stat(
                'gpu.png', sw if stacked else 4, stacked,
                name='GPU', color=MCOL['gpu'])
            self.spark_gpu = spark(f); self._tip_cells.append((f, 'gpu', None))
        def b_net():
            f = new_cell()
            # icon follows the default-route interface type: Wi-Fi arcs, LAN
            # topology for cable, the globe when undetermined (e.g. offline)
            _NET_FILE = {'wifi': 'net_wifi.png', 'eth': 'net_eth.png'}
            kind = getattr(self._slow, 'net_kind', None)
            # glass: arrows only, no cable/globe glyph (it dwarfed the cell)
            self.lbl_net_icon = (None if glass
                                 else icon(_NET_FILE.get(kind, 'net.png'), f))
            self._net_kind_shown = kind
            self._net_icon_imgs = {}
            if self.lbl_net_icon is not None:
                try:
                    for k in ('wifi', 'eth', None):
                        self._net_icon_imgs[k] = load_icon_img(_NET_FILE.get(k, 'net.png'))
                except Exception:
                    self._net_icon_imgs = {}
            nfr = tk.Frame(f, bg=cell_bg); nfr.pack(side='left', padx=2)
            def net_row(arrow, color):
                row = tk.Frame(nfr, bg=cell_bg); row.pack(side='top', anchor='w')
                tk.Label(row, text=arrow, fg=color, bg=cell_bg, font=nf, padx=0).pack(side='left')
                # LOCKED width: in bits mode _fmt can yield 7 chars ("12.5 Mb",
                # "10.5 Gb") while other ticks are 6 → the cell kept resizing and
                # the layered window flashed a black strip on each grow (the
                # -transparentcolor key is only re-asserted in _position(), not
                # per tick). Consolas is monospaced, so a fixed width=7 box with
                # the value padded to exactly 7 chars (see :>7 in _update_once)
                # never changes size — and because text fills the box exactly,
                # there is no leftover transparent cell showing the dark taskbar
                # (the bug the old 'width=7 + :>6' combo caused).
                v = tk.Label(row, text='    0 K',
                             fg=(MCOL['net'] if glass else valcol), bg=cell_bg,
                             font=nf, anchor='w', padx=2, width=7)
                v.pack(side='left'); self._rgb_targets.append(v); return v
            self.lbl_up = net_row('▲', self.COLORS['up'])
            self.lbl_dn = net_row('▼', self.COLORS['dn'])
            self.spark_net = spark(f)
            self._tip_cells.append((f, 'net', None))
        def b_disk():
            f = new_cell(); icon('disk.png', f)
            dfr = tk.Frame(f, bg=cell_bg); dfr.pack(side='left', padx=2)
            def disk_row(arrow, color):
                row = tk.Frame(dfr, bg=cell_bg); row.pack(side='top', anchor='w')
                tk.Label(row, text=arrow, fg=color, bg=cell_bg, font=nf, padx=0).pack(side='left')
                # natural width to avoid showing the bare taskbar through
                v = tk.Label(row, text=' 0 K',
                             fg=(MCOL['disk'] if glass else valcol), bg=cell_bg,
                             font=nf, anchor='w', padx=2)
                v.pack(side='left'); self._rgb_targets.append(v); return v
            self.lbl_disk_r = disk_row('R', self.COLORS['dn'])
            self.lbl_disk_w = disk_row('W', self.COLORS['up'])
            self._tip_cells.append((f, 'disk', None))
            # per-drive space % cells (e.g. C: 60%) live with the disk cell
            for drive in self.cfg.get('disks', []):
                fd = new_cell(); icon('disk.png', fd)
                lbl = tk.Label(fd, text=f'{drive[0]} ..', fg=valcol, bg=cell_bg,
                               font=nf if stacked else vf, width=6, anchor='w', padx=2)
                lbl.pack(side='left'); self._rgb_targets.append(lbl)
                self._disk_lbls[drive] = lbl
                self._tip_cells.append((fd, 'diskspace', drive))
        def b_wifi():
            # stacked: band on top (2.4 / 5 / 6 GHz), signal % below
            f, self.lbl_wifi, self.lbl_wifi_top = stat(
                'net_wifi.png', sw if stacked else 4, stacked,
                name='WIFI', color=MCOL['wifi'])
            self._tip_cells.append((f, 'wifi', None))
        def b_batt():
            if not self._has_batt: return
            # battery shows just "%" (no second metric like CPU's GHz), so it
            # gets no top line — a single centered row, unlike the two-row
            # stat() cells, since there's nothing to put above it
            f, self.lbl_batt, _ = stat('battery.png', sw if stacked else 5, False,
                                       name='BAT', color=MCOL['batt'])
            self._tip_cells.append((f, 'batt', None))
        def b_power():
            f = new_cell()
            tk.Label(f, text='⚡', fg='#ffd64a', bg=cell_bg,
                     font=('Segoe UI', big), padx=2).pack(side='left')
            if stacked:
                col = tk.Frame(f, bg=cell_bg); col.pack(side='left', padx=(0, 2))
                # natural width — no extra transparent space showing the bar
                # fixed width: "{watts} W" swings 3↔5 chars each tick → lock it
                # (like the net cell) so the bar never resizes / flashes black
                self.lbl_power_top = tk.Label(col, text='', fg=(MCOL['power'] if glass else valcol),
                                              bg=cell_bg,
                                              font=nf, anchor='w', padx=0, width=5)
                self.lbl_power_top.pack(side='top', anchor='w'); self._rgb_targets.append(self.lbl_power_top)
                self.lbl_power = tk.Label(col, text='', fg=(MCOL['power'] if glass else valcol),
                                              bg=cell_bg,
                                          font=nf, anchor='w', padx=0)
                self.lbl_power.pack(side='top', anchor='w'); self._rgb_targets.append(self.lbl_power)
            else:
                self.lbl_power_top = None
                self.lbl_power = tk.Label(f, text='', fg=(MCOL['power'] if glass else valcol),
                                              bg=cell_bg,
                                          font=vf, anchor='w', padx=2, width=5)
                self.lbl_power.pack(side='left'); self._rgb_targets.append(self.lbl_power)
            self._tip_cells.append((f, 'power', None))
        def b_weather():
            f = new_cell()
            self.lbl_wx_icon = tk.Label(f, image=self._wx_icons.get('wx_cloudy'),
                                        bg=cell_bg, bd=0)
            self.lbl_wx_icon.pack(side='left', padx=(4, 1))
            if glass:
                # temperature big, city muted underneath
                col = tk.Frame(f, bg=cell_bg); col.pack(side='left', padx=1)
                self.lbl_wx = tk.Label(col, text='', fg=MCOL['weather'],
                                       bg=cell_bg,
                                       font=('Segoe UI', big + 1, 'bold'),
                                       anchor='w', padx=1, pady=0)
                self.lbl_wx.pack(side='top', anchor='w')
                self._rgb_targets.append(self.lbl_wx)
                self.lbl_wx_city = tk.Label(col, text='', fg=muted,
                                            bg=cell_bg,
                                            font=('Segoe UI', max(7, small - 3)),
                                            anchor='w', padx=1, pady=0)
                self.lbl_wx_city.pack(side='top', anchor='w')
            else:
                self.lbl_wx_city = None
                self.lbl_wx = tk.Label(f, text='', fg=valcol,
                                       bg=cell_bg,
                                       font=(vf if not stacked else nf), width=5, anchor='w', padx=2)
                self.lbl_wx.pack(side='left'); self._rgb_targets.append(self.lbl_wx)
            self._tip_cells.append((f, 'weather', None))
        builders = {'cpu': b_cpu, 'ram': b_ram, 'gpu': b_gpu, 'net': b_net,
                    'wifi': b_wifi, 'disk': b_disk, 'batt': b_batt, 'power': b_power,
                    'weather': b_weather}
        visible_keys = {
            'cpu': 'show_cpu', 'ram': 'show_ram', 'gpu': 'show_gpu',
            'net': 'show_net', 'wifi': 'show_wifi', 'disk': 'show_disk',
            'batt': 'show_batt', 'power': 'show_power', 'weather': 'show_weather',
        }
        if getattr(self, '_slow', None) is not None:
            self._slow.wifi_wanted = bool(self.cfg.get('show_wifi'))
        # Resolve order, then forcibly push critical cells to the end if asked
        order = list(self.cfg.get('cell_order') or DEFAULT_CELL_ORDER)
        for cid in DEFAULT_CELL_ORDER:
            if cid not in order: order.append(cid)
        # Build cells in order
        for cid in order:
            if not self.cfg.get(visible_keys.get(cid, ''), False): continue
            try:
                builders[cid]()
            except Exception as _swallowed:
                _note('Widget._build_ui', _swallowed)

        # Pomodoro cell: only while a timer runs or is paused, last in
        # the bar in both styles. Fixed-width time so the bar never
        # resizes per second; click (without dragging) opens the panel.
        self.lbl_pomo = None
        self._pomo_cell = None
        if getattr(self, '_pomo', {}).get('active'):
            f = new_cell()
            tk.Label(f, text='🍅', fg=valcol, bg=cell_bg,
                     font=('Segoe UI', big), padx=2).pack(side='left')
            self.lbl_pomo = tk.Label(f, text='25:00', fg='#f85149',
                                     bg=cell_bg, font=vf, width=5,
                                     anchor='w', padx=2)
            self.lbl_pomo.pack(side='left')
            self._pomo_cell = f
            self._pomo_paint()

        # place cells according to orientation (no separators in either
        # style; glass cells stretch to the full bar height/width so the
        # hover hit area has no dead zones above/below shorter cells)
        for i, f in enumerate(cells):
            if vertical:
                if glass:
                    f.pack(side='top', anchor='w', fill='x')
                else:
                    f.pack(side='top', anchor='w')
            elif glass:
                f.pack(side='left', fill='y')
            else:
                f.pack(side='left', padx=(0 if i == 0 else 7, 0))

        if glass:
            # Hover by POINTER POLLING, not Enter/Leave: exact-key pixels
            # are click-through on Windows and child widgets fragment
            # Enter/Leave, which left dead spots all over the transparent
            # bar (gaps, padding, above/below shorter cells, icon edges).
            # Polling the pointer against the bar rect + cell rects makes
            # EVERY point of the bar belong to its nearest cell — hover
            # highlight and tooltip alike — with no flicker between
            # children. Drag/tooltips/pomodoro click are unaffected.
            def _set_cell_bg(frame, bg):
                try:
                    frame.config(bg=bg)
                    for w in self._all_widgets(frame):
                        try: w.config(bg=bg)
                        except Exception: pass
                except Exception as _swallowed:
                    _note('Widget._build_ui._set_cell_bg', _swallowed)
            _tip_map = {id(fr): (k, x, fr) for fr, k, x in self._tip_cells}
            self._glass_cells = cells
            def _hover_poll():
                try:
                    cur = None
                    if self._visible and cells:
                        x, y = self.root.winfo_pointerxy()
                        bx, by = self._bar_screen_xy()
                        bw = self.root.winfo_width(); bh = self.root.winfo_height()
                        if bx <= x < bx + bw and by <= y < by + bh:
                            best = None
                            for f in cells:
                                fx, fy = f.winfo_rootx(), f.winfo_rooty()
                                fw, fh = f.winfo_width(), f.winfo_height()
                                if fx <= x < fx + fw and fy <= y < fy + fh:
                                    cur = f; break
                                d = (abs(fy + fh / 2 - y) if vertical
                                     else abs(fx + fw / 2 - x))
                                if best is None or d < best[0]:
                                    best = (d, f)
                            if cur is None and best is not None:
                                cur = best[1]
                    if cur is not getattr(self, '_hover_cell', None):
                        prev = getattr(self, '_hover_cell', None)
                        if prev is not None:
                            _set_cell_bg(prev, cell_bg)
                        self._hover_cell = cur
                        if cur is not None:
                            _set_cell_bg(cur, hover_bg)
                            tip = _tip_map.get(id(cur))
                            if tip and self.cfg.get('tooltips') and \
                                    getattr(self, '_tip_for', None) != tip:
                                if self._tip_hide_job:
                                    try: self.root.after_cancel(self._tip_hide_job)
                                    except Exception: pass
                                    self._tip_hide_job = None
                                self._show_tip(*tip)
                        elif getattr(self, '_tip', None) is not None and \
                                not self._tip_hide_job:
                            self._tip_hide_job = self.root.after(180, self._hide_tip)
                except Exception as _swallowed:
                    _note('Widget._build_ui._hover_poll', _swallowed)
                self._hover_poll_job = self.root.after(40, _hover_poll)
            self._hover_poll_job = self.root.after(40, _hover_poll)

        # hover tooltips with details
        if self.cfg.get('tooltips') and not glass:
            for frame, kind, extra in self._tip_cells:
                self._bind_hover(frame, kind, extra)

        # (re)bind drag + right-click to all the new widgets
        if hasattr(self, '_show_menu'):
            self._bind_events()

        # Pomodoro cell click -> panel (added after drag binding; a real
        # drag moves >5px and must not open anything)
        if getattr(self, '_pomo_cell', None) is not None:
            press = {}
            def _pomo_press(e):
                press['xy'] = (e.x_root, e.y_root)
            def _pomo_release(e):
                x0, y0 = press.get('xy', (e.x_root, e.y_root))
                if abs(e.x_root - x0) <= 5 and abs(e.y_root - y0) <= 5:
                    self._open_customize('pomodoro')
            for w in self._all_widgets(self._pomo_cell):
                w.bind('<Button-1>', _pomo_press, add='+')
                w.bind('<ButtonRelease-1>', _pomo_release, add='+')

    # ── colors ─────────────────────────────────────────────────────────
    # glass metric colours (also used for the sparklines)
    GLASS_COLORS = {'cpu': '#58a6ff', 'ram': '#3fb950', 'gpu': '#bc8cff',
                    'net': '#ffa657'}

    def _load_color(self, p, base=None):
        if self.cfg.get('theme') == 'rgb':
            return self._rgb_color        # animation owns the color
        if p >= 85: return '#f85149'
        if p >= 70: return '#ff7b72'
        if p >= 50: return '#ffa657'
        # glass: calm state keeps the metric's own colour (darker variant
        # on a light taskbar, where the bright tones wash out)
        if base and getattr(self, '_glass', False):
            if getattr(self, '_glass_light', False):
                return {'#58a6ff': '#0969da', '#3fb950': '#1a7f37',
                        '#bc8cff': '#8250df'}.get(base, base)
            return base
        return self.theme['val']

    def _spark_color(self):
        if self.cfg.get('theme') == 'rgb':
            return self._rgb_color
        return self.theme['spark']

    def _draw_spark(self, canvas, hist, color=None, normalize=False):
        if not canvas: return
        canvas.delete('all')
        if len(hist) < 2: return
        glass = getattr(self, '_glass', False)
        vals = list(hist)[-20:] if glass else list(hist)
        if len(vals) < 2: return
        w = int(canvas['width']); h = int(canvas['height'])
        # throughput has no natural 0-100 scale: normalise to the window max
        top = max(vals) if normalize else 100.0
        if top <= 0:
            top = 1.0
        step = w / max(1, (20 if glass else hist.maxlen) - 1)
        pts = []
        for i, v in enumerate(vals):
            x = i * step
            y = h - 1 - (min(v, top) / top) * (h - 2)
            pts.append((x, y))
        flat = [c for p in pts for c in p]
        col = color or self._spark_color()
        if self.cfg.get('theme') == 'rgb':
            col = self._rgb_color
        elif glass and not normalize and vals[-1] >= 85:
            col = '#f85149'               # over the limit: red, like the value
        if glass:
            # soft fill under the line: metric colour blended into whatever
            # the cell sits on (taskbar key when transparent, else panel)
            try:
                panel = getattr(self, '_spark_bg', CUST_THEME['panel'])
                _a = 0.18 if getattr(self, '_glass_clear', False) else 0.28
                mix = '#' + ''.join(
                    f'{int(int(col[i:i+2], 16) * _a + int(panel[i:i+2], 16) * (1 - _a)):02x}'
                    for i in (1, 3, 5))
                canvas.create_polygon(
                    flat + [pts[-1][0], h - 1, pts[0][0], h - 1],
                    fill=mix, outline='')
            except Exception as _swallowed:
                _note('Widget._draw_spark', _swallowed)
        canvas.create_line(*flat, fill=col, width=2, smooth=True)

    # ── RGB animation (gaming theme) ───────────────────────────────────
    def _animate(self):
        try:
            if self.cfg.get('theme') == 'rgb' and self._visible:
                self._rgb_hue = (self._rgb_hue + 0.012) % 1.0
                self._rgb_color = hsv_to_hex(self._rgb_hue)
                # rainbow wave: each metric is offset along the spectrum
                n = max(1, len(self._rgb_targets))
                for i, w in enumerate(self._rgb_targets):
                    try: w.config(fg=hsv_to_hex((self._rgb_hue + i / n) % 1.0))
                    except Exception as _swallowed: _note('Widget._animate', _swallowed)
                comp = hsv_to_hex((self._rgb_hue + 0.5) % 1.0, 0.9, 0.5)
                for s in self._sep_labels:
                    try: s.config(fg=comp)
                    except Exception as _swallowed: _note('Widget._animate', _swallowed)
                if self.spark_cpu: self._draw_spark(self.spark_cpu, self._hist['cpu'])
                if self.spark_ram: self._draw_spark(self.spark_ram, self._hist['ram'])
                if getattr(self, 'spark_gpu', None):
                    self._draw_spark(self.spark_gpu, self._hist['gpu'])
                if getattr(self, 'spark_net', None):
                    self._draw_spark(self.spark_net, self._hist['net'],
                                     normalize=True)
                delay = 60
            else:
                delay = 400
        except Exception:
            delay = 400
        self.root.after(delay, self._animate)

    def _fmt(self, delta_bytes):
        """Format a per-interval byte delta as a per-second rate (bytes or bits)."""
        secs = max(0.001, self.cfg['interval'] / 1000.0)
        return self._fmt_rate(delta_bytes / secs)

    def _fmt_disk(self, delta_bytes):
        """Disk throughput is always bytes/s, like Task Manager: the bits
        setting is for the network (where ISPs quote Mbps), and "R 5.8 Mb"
        on a disk read like nothing anyone else shows."""
        b = delta_bytes / max(0.001, self.cfg['interval'] / 1000.0)
        if b >= 1_073_741_824: return f'{b/1_073_741_824:.1f} GB'
        if b >= 1_048_576:
            mb = b / 1_048_576
            return f'{mb:.0f} MB' if mb >= 100 else f'{mb:.1f} MB'
        if b >= 1024:          return f'{b/1024:.0f} KB'
        return f'{b:.0f} B'

    def _fmt_rate(self, per_sec):
        """Format a bytes-per-second value in the user's unit (bytes or bits)."""
        if self.cfg.get('net_unit') == 'bits':
            bits = per_sec * 8
            if bits >= 1e9: return f'{bits/1e9:.1f} Gb'
            if bits >= 1e6:
                mb = bits/1e6
                return f'{mb:.0f} Mb' if mb >= 100 else f'{mb:.1f} Mb'
            if bits >= 1e3: return f'{bits/1e3:.0f} Kb'
            return f'{bits:.0f} b'
        # bytes
        b = per_sec
        if b >= 1_073_741_824: return f'{b/1_073_741_824:.1f} G'
        if b >= 1_048_576:
            mb = b / 1_048_576
            return f'{mb:.0f} M' if mb >= 100 else f'{mb:.1f} M'
        if b >= 1024:          return f'{b/1024:.0f} K'
        return f'{b:.0f} B'

    # ── taskbar docking & z-order ──────────────────────────────────────
    def _bar_hwnd(self):
        """Native HWND of the bar's top-level frame."""
        u = ctypes.windll.user32
        return u.GetParent(self.root.winfo_id()) or self.root.winfo_id()

    def _bar_screen_xy(self):
        """True on-screen (x, y) of the bar straight from Win32 — more
        robust than Tk's winfo_x/y for anything that must match the real
        pixels (tooltips, toasts, drag, the chroma-key sampler)."""
        try:
            r = RECT()
            ctypes.windll.user32.GetWindowRect(self._bar_hwnd(), ctypes.byref(r))
            return r.left, r.top
        except Exception as _swallowed:
            _note('Widget._bar_screen_xy', _swallowed)
            return self.root.winfo_x(), self.root.winfo_y()

    def _set_bar_pos(self, x, y):
        """Place the bar at SCREEN coords (x, y)."""
        try:
            self.root.geometry(f'+{x}+{y}')
        except Exception as _swallowed:
            _note('Widget._set_bar_pos', _swallowed)

    # NOTE (investigated 2026-07-23, do not retry blindly): reparenting the
    # bar INTO Shell_TrayWnd (SetParent, the TrafficMonitor approach) was
    # implemented and live-tested here in the hope of surviving the Start
    # menu. The dock itself worked — but the moment Start opened, this
    # Windows build (11 / 26200) actively EVICTED the foreign child: our
    # window was silently reparented back to the desktop with its styles
    # mangled. The shell owns its band; there is no supported way for a
    # normal app to stay visible over Start/Search/Notification Center.
    # The tray icon's live-CPU tooltip is the sanctioned workaround (the
    # tray stays interactive while Start is open).

    # ── keep above games / fullscreen apps ─────────────────────────────
    def _keep_on_top(self):
        """Re-assert TOPMOST above every other window.

        'Above the taskbar' mode: a plain HWND_TOPMOST re-assert is enough.

        'On the taskbar' mode: the taskbar's own surface keeps re-stacking over
        us, and a plain HWND_TOPMOST is a *no-op* when we are already topmost —
        so it never lifts us back. Instead we briefly drop to NOTOPMOST and
        re-insert at the very TOP of the topmost band, which reliably raises us
        over the taskbar. Both calls run inside a single compositor frame, so
        there is no visible flicker."""
        try:
            u = ctypes.windll.user32
            hwnd = self._bar_hwnd()
            HWND_TOPMOST = -1; HWND_NOTOPMOST = -2
            f = 0x0001 | 0x0002 | 0x0010   # NOSIZE | NOMOVE | NOACTIVATE
            if self.cfg.get('on_taskbar'):
                u.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, f)
                u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, f)
                u.BringWindowToTop(hwnd)
            else:
                u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, f)
        except Exception as _swallowed:
            _note('Widget._keep_on_top', _swallowed)

    def _trim_loop(self):
        """Trim the working set now and every 5 minutes after."""
        _trim_working_set()
        try: self.root.after(300000, self._trim_loop)
        except Exception as _swallowed: _note('Widget._trim_loop', _swallowed)

    def _foreground_loop(self):
        """Keep the widget reliably above all other windows."""
        if self._visible:
            self._keep_on_top()
        # When docked ON the taskbar we must out-race the taskbar's own repaints,
        # so re-assert TOPMOST very frequently; floating just above the bar needs
        # only a light periodic touch.
        interval = 30 if self.cfg.get('on_taskbar') else 250
        self.root.after(interval, self._foreground_loop)

    def _is_fullscreen_foreground(self):
        """True if the taskbar is currently COVERED by a fullscreen surface
        (game / fullscreen video) → the bar should hide, like the clock.

        Probed by asking what is visually on top at the clock corner
        (WindowFromPoint respects the compositor's z-bands): if the taskbar
        itself answers, it is showing and the bar stays; if the fullscreen
        app answers, the taskbar is covered and the bar hides with it.

        The old check guessed from the FOREGROUND window's geometry
        ("fills its monitor exactly → fullscreen") — but borderless
        desktop apps (Electron: Claude, Discord, …) legitimately have an
        exact-monitor rect while the taskbar still floats above them, so
        merely FOCUSING such an app hid the bar. Probing the taskbar's own
        spot answers the actual question instead of inferring it.
        Result is cached for 250 ms so Win32 calls don't hit every tick."""
        now = time.monotonic()
        if now - getattr(self, '_fs_ts', 0.0) < 0.25:
            return getattr(self, '_fs_cache', False)
        self._fs_ts = now
        try:
            u = ctypes.windll.user32
            class _PT(ctypes.Structure):
                _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]
            u.WindowFromPoint.argtypes = [_PT]
            u.WindowFromPoint.restype = ctypes.c_void_p
            sw = u.GetSystemMetrics(0); sh = u.GetSystemMetrics(1)
            h = u.WindowFromPoint(_PT(sw - 8, sh - 8))   # clock corner
            GA_ROOT = 2
            root = u.GetAncestor(ctypes.c_void_p(h), GA_ROOT) if h else None
            buf = ctypes.create_unicode_buffer(64)
            if root:
                u.GetClassNameW(ctypes.c_void_p(root), buf, 64)
            result = buf.value not in ('Shell_TrayWnd', 'Shell_SecondaryTrayWnd')
            if root and root == self._bar_hwnd():
                result = False   # probe hit our own bar → taskbar area is ours
            self._fs_cache = result
            return result
        except Exception:
            self._fs_cache = False
            return False

    def _follow_taskbar(self):
        """Hide/show the widget together with the taskbar (like the clock)."""
        if not self.cfg.get('follow_taskbar', True):
            if not self._visible:
                self.root.deiconify(); self._visible = True
            self._keep_on_top()
            return
        hide = self._is_fullscreen_foreground()
        if hide and self._visible:
            self.root.withdraw(); self._visible = False
        elif not hide and not self._visible:
            self.root.deiconify(); self._visible = True
            self._keep_on_top()
        elif self._visible:
            self._keep_on_top()

    # ── process sampler (feeds the tooltips) ───────────────────────────
    def _proc_sampler(self):
        # IMPORTANT: psutil.process_iter holds the Python GIL while scanning
        # all processes (200-500 ms on busy systems). That blocked the Tk
        # main thread every 2 s and made the customize window appear to
        # "freeze". We now:
        #   - skip the scan when no tooltip is currently visible
        #   - poll every 5 s instead of 2
        #   - warm up cpu_percent only ONCE at start (cheap)
        try:
            for p in psutil.process_iter():
                try: p.cpu_percent()
                except Exception as _swallowed: _note('Widget._proc_sampler', _swallowed)
        except Exception as _swallowed:
            _note('Widget._proc_sampler', _swallowed)
        ncpu = psutil.cpu_count() or 1
        while True:
            time.sleep(5.0)
            # only do the heavy scan when the user is actually looking at a tip
            if not (getattr(self, '_tip', None) is not None
                    or getattr(self, '_customize', None) is not None):
                continue
            procs = []
            try:
                for p in psutil.process_iter(['name', 'memory_info']):
                    try:
                        nm = p.info.get('name') or '?'
                        if nm in ('System Idle Process', 'Idle') or p.pid == 0:
                            continue
                        mi = p.info.get('memory_info')
                        procs.append((nm, p.cpu_percent(), mi.rss if mi else 0))
                    except Exception as _swallowed:
                        _note('Widget._proc_sampler', _swallowed)
                        continue
            except Exception as _swallowed:
                _note('Widget._proc_sampler', _swallowed)
                continue
            tc = sorted(procs, key=lambda x: x[1], reverse=True)[:3]
            tm = sorted(procs, key=lambda x: x[2], reverse=True)[:3]
            self._proc_top = {'cpu': [(n, c / ncpu) for n, c, m in tc],
                              'mem': [(n, m) for n, c, m in tm]}

    # ── auto-update check ──────────────────────────────────────────────
    def _update_check_worker(self):
        time.sleep(8)
        self._check_updates()

    def _check_updates(self):
        if not self.cfg.get('check_updates', True):
            return
        try:
            if time.time() - float(self.cfg.get('last_update_check', 0)) < 12 * 3600:
                return
        except Exception as _swallowed:
            _note('Widget._check_updates', _swallowed)
        try:
            data = _http_json(RELEASES_API, timeout=8)
            tag = (data.get('tag_name') or '').lstrip('vV')
            self.cfg['last_update_check'] = int(time.time())
            save_config(self.cfg)
            if tag and _ver_tuple(tag) > _ver_tuple(VERSION):
                self._update_tag = tag
                try:
                    if getattr(self, '_tray', None):
                        self._tray.notify(
                            f'{DISPLAY_NAME} {tag} — ' + UPDATE_LABEL.get(self.lang, UPDATE_LABEL['en']),
                            DISPLAY_NAME)
                except Exception as _swallowed:
                    _note('Widget._check_updates', _swallowed)
        except Exception as _swallowed:
            _note('Widget._check_updates', _swallowed)

    def _open_releases(self):
        try:
            webbrowser.open(RELEASES_URL)
        except Exception as _swallowed:
            _note('Widget._open_releases', _swallowed)

    # ── hover tooltips ─────────────────────────────────────────────────
    def _all_widgets(self, w):
        out = [w]
        for c in w.winfo_children():
            out += self._all_widgets(c)
        return out

    def _bind_hover(self, frame, kind, extra):
        def on_enter(_e, k=kind, x=extra, fr=frame):
            if self._tip_hide_job:
                try: self.root.after_cancel(self._tip_hide_job)
                except Exception as _swallowed: _note('Widget._bind_hover.on_enter', _swallowed)
                self._tip_hide_job = None
            self._show_tip(k, x, fr)
        def on_leave(_e):
            self._tip_hide_job = self.root.after(180, self._hide_tip)
        for w in self._all_widgets(frame):
            w.bind('<Enter>', on_enter, add='+')
            w.bind('<Leave>', on_leave, add='+')

    def _request_ping(self):
        """Measure latency now, off the UI thread, then refresh the Network
        tooltip if it is still open. The tooltip is the only consumer."""
        if getattr(self, '_ping_busy', False):
            return
        self._ping_busy = True
        inbox = queue.SimpleQueue()   # worker -> UI thread, see _ui_pump
        def work():
            try:
                self._slow.ping_ms = _ping_latency_ms()
                self._slow.ping_ts = time.time()
            except Exception as _swallowed:
                _note('Widget._request_ping', _swallowed)
            finally:
                self._ping_busy = False
            inbox.put(self._refresh_net_tip)
        t = threading.Thread(target=work, daemon=True, name='Ping')
        t.start()
        _ui_pump(self.root, inbox, t.is_alive)

    def _refresh_net_tip(self):
        tf = getattr(self, '_tip_for', None)
        if self._tip is not None and tf and tf[0] == 'net':
            self._show_tip(*tf)

    def _hide_tip(self):
        self._tip_hide_job = None
        self._tip_for = None
        if self._tip is not None:
            try: self._tip.destroy()
            except Exception as _swallowed: _note('Widget._hide_tip', _swallowed)
            self._tip = None

    @staticmethod
    def _hb(n):
        n = float(n)
        for u in ('B', 'KB', 'MB', 'GB', 'TB'):
            if n < 1024: return (f'{n:.0f} {u}' if u == 'B' else f'{n:.1f} {u}')
            n /= 1024
        return f'{n:.1f} PB'

    @staticmethod
    def _used_total(used, total):
        """Compact 'used/total' GB string that fits a 7-char column."""
        if not total:
            return f'{used:.1f}'
        if total >= 100:
            return f'{used:.0f}/{total:.0f}'
        return f'{used:.1f}/{total:.0f}'

    @staticmethod
    def _glass_used_total(used, total, decimals=0):
        """Glass label 'used/total' GB: RAM '9/18', VRAM '1.2/8'.

        The total keeps one decimal only when it is not (near-)whole —
        '15.9' stays truthful instead of rounding up to a size the
        machine does not have. No total known -> used only, with unit."""
        def fmt(v, d):
            s = f'{v:.{d}f}'
            return s[:-2] if s.endswith('.0') else s
        if not total or total <= 0:
            return f'{used:.{decimals}f} GB'
        return f'{fmt(used, decimals)}/{fmt(total, 1)}'

    def _tip_content(self, kind, extra):
        GREEN='#3fb950'; ORANGE='#ffa657'; BLUE='#58a6ff'; PURPLE='#a371f7'; RED='#f85149'
        tp = self.tip
        rows = []; bars = []; title = ('', '')
        try:
            if kind == 'cpu':
                cpu = sum(self._percpu)/len(self._percpu) if self._percpu else psutil.cpu_percent()
                ghz = self._cpufreq.read_ghz()
                title = ('CPU', f'{cpu:.0f}%' + (f'  ·  {ghz:.1f} GHz' if ghz else ''))
                rows.append((tp('top'), '', None))
                for n, c in self._proc_top.get('cpu', []) or [(tp('sampling'), None)]:
                    rows.append((n[:18], (f'{c:.1f}%' if c is not None else ''), ORANGE))
                bars = list(self._percpu)
            elif kind == 'ram':
                vm = psutil.virtual_memory()
                title = ('RAM', f'{vm.used/1073741824:.1f} / {vm.total/1073741824:.1f} GB')
                rows.append((tp('used'), f'{vm.percent:.0f}%', ORANGE))
                rows.append((tp('free'), f'{vm.available/1073741824:.1f} GB', GREEN))
                rows.append((tp('top'), '', None))
                for n, m in self._proc_top.get('mem', []) or [(tp('sampling'), None)]:
                    rows.append((n[:18], (self._hb(m) if m is not None else ''), GREEN))
            elif kind == 'gpu':
                title = ('GPU', (f'{self._gpu:.0f}%' if self._gpu is not None else 'n/a'))
                if self._gpu_mem is not None and self._vram_total:
                    rows.append(('VRAM', f'{self._gpu_mem:.1f} / {self._vram_total:.1f} GB', GREEN))
                    rows.append((tp('vramused'), f'{self._gpu_mem / self._vram_total * 100:.0f}%', ORANGE))
                elif self._gpu_mem is not None:
                    rows.append((tp('vramused'), f'{self._gpu_mem:.1f} GB', GREEN))
                elif self._vram_total:
                    rows.append(('VRAM', f'{self._vram_total:.1f} GB', GREEN))
                try: self._slow.request_gpu_temp()
                except Exception as _swallowed: _note('Widget._tip_content', _swallowed)
                gt = self._slow.nvidia_temp_c
                if gt is None:
                    gt = self._slow.lhm_gpu_temp_c
                if gt is not None:
                    rows.append((tp('temp'), f'{gt:.0f}°C',
                                 RED if gt >= 85 else (ORANGE if gt >= 70 else GREEN)))
                rows.append((tp('source'), '', None))
            elif kind == 'net':
                title = (self.t('net'), '')
                nk = getattr(self._slow, 'net_kind', None)
                if nk:
                    rows.append((tp('status'),
                                 '📶 Wi-Fi' if nk == 'wifi' else '🖧 Ethernet', BLUE))
                if nk == 'wifi':
                    wi = getattr(self._slow, 'wifi', None) or {}
                    if wi.get('ssid'):
                        rows.append((tp('wf_ssid'), wi['ssid'][:24], None))
                    sig = getattr(self._slow, 'wifi_signal', None)
                    if sig is not None:
                        rows.append((tp('signal'), f'{sig}%',
                                     GREEN if sig >= 60 else (ORANGE if sig >= 30 else RED)))
                cm = getattr(self, '_conn', None)
                if cm is not None and cm.online is not None:
                    # live from the connection monitor (every 3 s)
                    if cm.online is False:
                        since = (time.strftime('%H:%M', time.localtime(cm.down_since))
                                 if cm.down_since else '')
                        what = tp('cn_cause_local' if cm.down_cause == 'local' else 'cn_offline')
                        rows.append((what, (tp('cn_since').replace('{t}', since) if since else ''), RED))
                    if cm.ping_ms is not None and cm.online:
                        p = cm.ping_ms
                        txt = f'{p:.0f} ms'
                        if cm.jitter_ms is not None:
                            txt += f"  ·  {tp('cn_jitter')} {cm.jitter_ms:.0f}"
                        rows.append((tp('ping'), txt,
                                     GREEN if p < 60 else (ORANGE if p < 150 else RED)))
                    if cm.loss_pct is not None:
                        lp = cm.loss_pct
                        rows.append((tp('cn_loss5'), f'{lp:.1f}%',
                                     GREEN if lp < 1 else (ORANGE if lp < 5 else RED)))
                else:
                    ping = (getattr(self._slow, 'ping_ms', None)
                            if time.time() - getattr(self._slow, 'ping_ts', 0) < 15 else None)
                    if ping is not None:
                        rows.append((tp('ping'), f'{ping} ms',
                                     GREEN if ping < 60 else (ORANGE if ping < 150 else RED)))
                rows.append((tp('session') + ' ↑', self._hb(self._net.session_up), BLUE))
                rows.append((tp('session') + ' ↓', self._hb(self._net.session_dn), GREEN))
                rows.append((tp('total') + ' ↑', self._hb(self._net.total_up), None))
                rows.append((tp('total') + ' ↓', self._hb(self._net.total_dn), None))
            elif kind == 'wifi':
                wi = getattr(self._slow, 'wifi', None)
                sig = wi.get('signal') if wi else None
                title = ('Wi-Fi', f'{sig}%' if sig is not None else '')
                if not wi:
                    rows.append((tp('wf_none'), '', None))
                else:
                    if wi.get('ssid'):
                        rows.append((tp('wf_ssid'), wi['ssid'][:24], BLUE))
                    if sig is not None:
                        s_txt = f'{sig}%'
                        if wi.get('rssi') is not None:
                            s_txt += f"  ({wi['rssi']} dBm)"
                        rows.append((tp('signal'), s_txt,
                                     GREEN if sig >= 60 else (ORANGE if sig >= 30 else RED)))
                    if wi.get('band'):
                        b_txt = wi['band']
                        if wi.get('channel'):
                            b_txt += f"  ·  {tp('wf_channel')} {wi['channel']}"
                        rows.append((tp('wf_band'), b_txt, None))
                    if wi.get('gen'):
                        rows.append((tp('wf_standard'), wi['gen'], None))
                    if wi.get('rx'):
                        l_txt = f"↓ {wi['rx']}"
                        if wi.get('tx'):
                            l_txt += f"  ↑ {wi['tx']}"
                        rows.append((tp('wf_link'), l_txt + ' Mbps', PURPLE))
                    if wi.get('hidden') and 'band' in wi:
                        rows.append((tp('wf_hidden'), '', None))
            elif kind == 'disk':
                title = (self.t('disk') + ' I/O', '')
                rows.append((tp('perdisk'), '', None))
                if self._perdisk_rates:
                    for d, (rd, wr) in self._perdisk_rates.items():
                        rows.append((d[:14], f'{self._hb(rd)}/s · {self._hb(wr)}/s', PURPLE))
                else:
                    rows.append((tp('sampling'), '', None))
            elif kind == 'diskspace':
                u = psutil.disk_usage(extra + '\\')
                title = (extra, f'{u.percent:.0f}%')
                rows.append((tp('used'), self._hb(u.used), ORANGE))
                rows.append((tp('free'), self._hb(u.free), GREEN))
                rows.append((tp('total'), self._hb(u.total), None))
            elif kind == 'batt':
                b = psutil.sensors_battery()
                if b:
                    title = (self.t('batt'), f'{int(b.percent)}%')
                    rows.append((tp('status'),
                                 tp('charging') if b.power_plugged else tp('onbatt'), None))
                    if b.secsleft and b.secsleft > 0 and not b.power_plugged:
                        rows.append((tp('timeleft'), f'{b.secsleft//3600}h {(b.secsleft%3600)//60}m', None))
                    bh = getattr(self, '_batt_health', None)
                    if bh is not None:
                        rows.append((tp('bh_health'), f'{bh}%',
                                     GREEN if bh >= 80 else (ORANGE if bh >= 60 else RED)))
            elif kind == 'weather':
                title = (self.t('weather'), '')
                w = self._weather or {}
                if w:
                    unit = self.cfg.get('weather_unit', 'C')
                    usym = 'K' if unit == 'K' else '°' + unit
                    if w.get('city'): rows.append((str(w.get('city')), '', None))
                    rows.append((tp('now'), f"{w.get('temp','?')}{usym}", ORANGE))
                    if w.get('feels') is not None:
                        rows.append((tp('feels'), f"{w['feels']}{usym}", None))
                    if w.get('humidity'):
                        rows.append((tp('humidity'), f"{w['humidity']}%", BLUE))
                    if w.get('wind') is not None:
                        rows.append((tp('wind'), f"{w['wind']} {w.get('wind_unit','km/h')}", None))
                    daily = w.get('daily') or []
                    if daily:
                        rows.append((tp('forecast'), '', None))
                        wd = WDAYS.get(self.lang, WDAYS['en'])
                        for dd in daily:
                            nm = wd[dd['wd']] if 0 <= dd.get('wd', 0) < 7 else ''
                            rows.append((nm, f"{dd['tmin']}° / {dd['tmax']}°", GREEN))
                else:
                    rows.append((tp('loading'), '', None))
            elif kind == 'power':
                title = (POWER_LABEL.get(self.lang, POWER_LABEL['en']), '')
                p = self._power or {}
                if p:
                    total = p.get('total')
                    if total is not None:
                        rows.append((POWER_LABEL.get(self.lang, POWER_LABEL['en']) + ' total',
                                     f'{int(round(total))} W', ORANGE))
                    if p.get('cpu') is not None:
                        rows.append(('CPU', f"{int(round(p['cpu']))} W / {int(round(p['cpu_tdp']))} W TDP", BLUE))
                    if p.get('gpu') is not None:
                        rows.append(('GPU', f"{int(round(p['gpu']))} W / {int(round(p['gpu_tdp']))} W TDP", GREEN))
                    if p.get('source'):
                        src_label = {'nvml': 'nvidia-smi (exact)',
                                     'battery': 'battery rate (exact)',
                                     'estimate': 'TDP × utilisation'}.get(p['source'], p['source'])
                        rows.append(('Source', src_label, None))
                    if self._cpu_name_cached:
                        rows.append((self._cpu_name_cached[:30], '', None))
                    if self._gpu_name_cached:
                        rows.append((self._gpu_name_cached[:30], '', None))
                else:
                    rows.append((tp('loading'), '', None))
        except Exception:
            rows.append(('—', '', None))
        return title, rows, bars

    def _show_tip(self, kind, extra, frame):
        if not self.cfg.get('tooltips') or not self._visible:
            return
        title, rows, bars = self._tip_content(kind, extra)
        self._hide_tip()
        self._tip_for = (kind, extra, frame)
        cm = getattr(self, '_conn', None)
        if (kind == 'net' and (cm is None or cm.online is None)
                and time.time() - getattr(self._slow, 'ping_ts', 0) > 10):
            self._request_ping()          # arrives in ~15 ms and redraws this tip
        PANEL='#161b22'; LINE='#2d333b'; GREY='#8b96a2'; WHITE='#ecf2f8'
        tcol = {'cpu':'#58a6ff','ram':'#3fb950','gpu':'#39d3c3','net':'#58a6ff',
                'wifi':'#58a6ff',
                'disk':'#a371f7','diskspace':'#a371f7','batt':'#3fb950',
                'weather':'#ffa657'}.get(kind, '#58a6ff')
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True); tip.attributes('-topmost', True)
        try: tip.attributes('-alpha', 0.97)
        except Exception as _swallowed: _note('Widget._show_tip', _swallowed)
        outer = tk.Frame(tip, bg=LINE); outer.pack()
        inner = tk.Frame(outer, bg=PANEL); inner.pack(padx=1, pady=1)
        hdr = tk.Frame(inner, bg=PANEL); hdr.pack(fill='x', padx=12, pady=(9, 5))
        tk.Label(hdr, text=title[0], fg=tcol, bg=PANEL,
                 font=('Segoe UI', 10, 'bold')).pack(side='left')
        if title[1]:
            tk.Label(hdr, text='   '+title[1], fg=WHITE, bg=PANEL,
                     font=('Segoe UI', 10, 'bold')).pack(side='right')
        tk.Frame(inner, bg=LINE, height=1).pack(fill='x', padx=10)
        for label, value, vcol in rows:
            r = tk.Frame(inner, bg=PANEL); r.pack(fill='x', padx=12, pady=1)
            is_hdr = (value == '' or value is None)
            tk.Label(r, text=label, fg=(GREY if is_hdr else WHITE), bg=PANEL,
                     font=('Segoe UI', 9, 'bold' if is_hdr else 'normal')).pack(side='left')
            if not is_hdr:
                tk.Label(r, text=value, fg=vcol or WHITE, bg=PANEL,
                         font=('Segoe UI', 9, 'bold')).pack(side='right')
        if bars:
            bf = tk.Frame(inner, bg=PANEL); bf.pack(fill='x', padx=12, pady=(3, 9))
            tk.Label(bf, text=self.tip('cores'), fg=GREY, bg=PANEL,
                     font=('Segoe UI', 9)).pack(side='left', padx=(0, 8))
            cv = tk.Canvas(bf, width=len(bars)*9, height=18, bg=PANEL, highlightthickness=0)
            cv.pack(side='left')
            for i, v in enumerate(bars):
                h = max(1, int(16 * v / 100.0))
                cv.create_rectangle(i*9, 17-h, i*9+6, 17,
                                    fill=('#58a6ff' if v > 50 else '#2d5a96'), outline='')
        else:
            tk.Frame(inner, bg=PANEL, height=7).pack()
        tip.update_idletasks()
        tw = tip.winfo_reqwidth(); th = tip.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        # real screen coords of the hovered cell — every Tk widget has its
        # own native HWND, so this stays correct while the bar is docked
        # inside the taskbar (winfo_rootx would answer in stale coords)
        try:
            fr = RECT()
            ctypes.windll.user32.GetWindowRect(frame.winfo_id(), ctypes.byref(fr))
            fx, fy = fr.left, fr.top
        except Exception:
            fx, fy = frame.winfo_rootx(), frame.winfo_rooty()
        x = min(max(2, fx - 6), sw - tw - 4)
        y = fy - th - 6
        if y < 0: y = fy + frame.winfo_height() + 6
        tip.geometry(f'+{x}+{y}')
        self._tip = tip

    # ── update loop ────────────────────────────────────────────────────
    def _update(self):
        try:
            self._update_tick()
        except Exception as e:
            # runs twice a second: a persistent error must not flood the log
            _note('Widget._update_tick', e, tb=True)
        if getattr(self, '_shutting_down', False):
            return      # the window is gone; run() takes it from here
        # When a cell's text width changes (power watts, battery's ⚡ on plug-in,
        # GPU —/%, …) the layered window resizes. Windows does NOT
        # re-key the newly exposed strip, so a black band flashes unless we
        # re-assert -transparentcolor after the size settles. This is the same
        # remedy _position() applies after a rebuild, but applied per tick only
        # when the width actually changed (cheap no-op otherwise).
        if self.cfg.get('transparent_bg'):
            try:
                self.root.update_idletasks()
                w = self.root.winfo_reqwidth()
                if w != getattr(self, '_last_bar_w', None):
                    self._last_bar_w = w
                    self.root.attributes('-transparentcolor', self.bg)
            except Exception as _swallowed:
                _note('Widget._update', _swallowed)
        # ALWAYS reschedule, no matter what: a single bad sample (a flaky
        # PDH counter, a transient psutil error) must not freeze the widget.
        try:
            self.root.after(self.cfg.get('interval', 1000), self._update)
        except Exception as _swallowed:
            _note('Widget._update', _swallowed)

    def _update_tick(self):
        self._pomo_tick()
        self._follow_taskbar()
        # CPU% is always sampled so history stays continuous for sparklines
        try:    per = psutil.cpu_percent(percpu=True)
        except Exception: per = []
        self._percpu = per
        try:
            cpu = (sum(per) / len(per)) if per else psutil.cpu_percent()
        except Exception:
            cpu = 0.0
        self._hist['cpu'].append(cpu)
        self._update_tray_cpu(cpu)
        # once a minute: summing the month walks the whole day map
        _now = time.time()
        if _now - getattr(self, '_cap_checked', 0) >= 60:
            self._cap_checked = _now
            try:
                self._check_data_cap()
            except Exception as _swallowed:
                _note('Widget._update_tick', _swallowed)
            try:
                self._check_runtime_files()
            except Exception as _swallowed:
                _note('Widget._update_tick', _swallowed)
            if getattr(self, '_shutting_down', False):
                return
        self._perf_alert('cpu', cpu, 90, 80,
                          PERF_ALERT_TITLE.get(self.lang, PERF_ALERT_TITLE['en'])['cpu'],
                          f'{cpu:.0f}%')
        if self.lbl_cpu:
            ghz = self._cpufreq.read_ghz()
            if ghz is None:
                ghz = self._slow.cpu_freq_ghz  # pre-fetched by _SlowPoller
            if self.lbl_cpu_top is not None:
                # stacked: GHz on top, % below (glass: name + short detail)
                if getattr(self, '_glass', False):
                    self.lbl_cpu_top.config(
                        text=(f'CPU · {ghz:.1f} GHz' if ghz else 'CPU'))
                else:
                    self.lbl_cpu_top.config(text=(f'{ghz:.1f} GHz' if ghz else ''))
                self.lbl_cpu.config(text=f'{cpu:3.0f}%',
                                    fg=self._load_color(cpu, self.GLASS_COLORS['cpu']))
            else:
                # single row: show the row the user picked (percent or detail)
                if self.cfg.get('single_row_mode') == 'detail' and ghz:
                    txt = f'{ghz:.1f} GHz'
                else:
                    txt = f'{cpu:3.0f}%'
                    if self.cfg.get('cpu_freq') and ghz:
                        txt += f' {ghz:.1f}G'
                self.lbl_cpu.config(text=txt,
                                    fg=self._load_color(cpu, self.GLASS_COLORS['cpu']))
            self._draw_spark(self.spark_cpu, self._hist['cpu'],
                             color=self.GLASS_COLORS['cpu'] if getattr(self, '_glass', False) else None)
        if self.lbl_ram:
            vm = psutil.virtual_memory()
            ram = vm.percent
            self._hist['ram'].append(ram)
            self._perf_alert('ram', ram, 90, 80,
                              PERF_ALERT_TITLE.get(self.lang, PERF_ALERT_TITLE['en'])['ram'],
                              f'{ram:.0f}%')
            used_gb = vm.used / 1073741824
            if self.lbl_ram_top is not None:
                if getattr(self, '_glass', False):
                    self.lbl_ram_top.config(
                        text='RAM · ' + self._glass_used_total(
                            used_gb, vm.total / 1073741824))
                else:
                    self.lbl_ram_top.config(text=self._used_total(used_gb, vm.total / 1073741824))
                self.lbl_ram.config(text=f'{ram:3.0f}%',
                                    fg=self._load_color(ram, self.GLASS_COLORS['ram']))
            else:
                if self.cfg.get('single_row_mode') == 'detail':
                    txt = self._used_total(used_gb, vm.total / 1073741824)
                else:
                    txt = f'{ram:3.0f}%'
                    if self.cfg.get('ram_gb'):
                        txt += f' {used_gb:.1f}G'
                self.lbl_ram.config(text=txt,
                                    fg=self._load_color(ram, self.GLASS_COLORS['ram']))
            self._draw_spark(self.spark_ram, self._hist['ram'],
                             color=self.GLASS_COLORS['ram'] if getattr(self, '_glass', False) else None)
        if self.lbl_up:
            # sampled on the NetSampler thread (the OS call is ~5 ms)
            up_bps, dn_bps = self._net.up_bps, self._net.dn_bps
            # pad to 7 (the max _fmt width, e.g. "12.5 Mb"/"10.5 Gb") so the
            # monospaced, fixed-width=7 net cells never resize → no black strip
            self.lbl_up.config(text=f'{self._fmt_rate(up_bps):>7}')
            self.lbl_dn.config(text=f'{self._fmt_rate(dn_bps):>7}')
            self._hist['net'].append(up_bps + dn_bps)
            self._draw_spark(getattr(self, 'spark_net', None), self._hist['net'],
                             color=self.GLASS_COLORS['net'], normalize=True)
            # swap the cell icon when the connection type changes (Wi-Fi ⇄ cable)
            kind = getattr(self._slow, 'net_kind', None)
            if (self.lbl_net_icon is not None and self._net_icon_imgs
                    and kind != getattr(self, '_net_kind_shown', None)):
                img = self._net_icon_imgs.get(kind) or self._net_icon_imgs.get(None)
                if img is not None:
                    try: self.lbl_net_icon.config(image=img)
                    except Exception as _swallowed: _note('Widget._update_tick', _swallowed)
                self._net_kind_shown = kind
        if self.lbl_disk_r:
            try:
                d = psutil.disk_io_counters()
                if self._prev_disk:
                    rd = d.read_bytes  - self._prev_disk.read_bytes
                    wr = d.write_bytes - self._prev_disk.write_bytes
                    self.lbl_disk_r.config(text=f'{self._fmt_disk(rd):>7}')
                    self.lbl_disk_w.config(text=f'{self._fmt_disk(wr):>7}')
                self._prev_disk = d
            except Exception as _swallowed:
                _note('Widget._update_tick', _swallowed)
        # per-disk I/O rates (for the disk tooltip)
        if self.cfg.get('tooltips') and (self.lbl_disk_r or self._disk_lbls):
            try:
                pd = self._slow.disk_perdisk  # pre-fetched by _SlowPoller
                if pd and self._perdisk_prev:
                    secs = max(0.001, self.cfg['interval'] / 1000.0)
                    rates = {}
                    for k, v in pd.items():
                        p = self._perdisk_prev.get(k)
                        if p:
                            rates[k] = ((v.read_bytes - p.read_bytes) / secs,
                                        (v.write_bytes - p.write_bytes) / secs)
                    self._perdisk_rates = rates
                self._perdisk_prev = pd
            except Exception as _swallowed:
                _note('Widget._update_tick', _swallowed)
        # per-drive space % — throttled to every 5s (free space moves slowly,
        # and disk_usage hits the filesystem on every call)
        if self._disk_lbls:
            now_d = time.time()
            if now_d - getattr(self, '_diskspace_last_ts', 0) >= 5.0:
                self._diskspace_last_ts = now_d
                for drive, lbl in self._disk_lbls.items():
                    try:
                        u = psutil.disk_usage(drive + '\\')
                        lbl.config(text=f'{drive[0]} {u.percent:.0f}%',
                                   fg=self._load_color(u.percent))
                    except Exception as _swallowed:
                        _note('Widget._update_tick', _swallowed)
        if self.lbl_wifi:
            wi = self._slow.wifi    # pre-fetched by _SlowPoller
            sig = wi.get('signal') if wi else None
            if sig is None:
                self.lbl_wifi.config(text=' —', fg=self.theme['val'])
                if self.lbl_wifi_top is not None:
                    self.lbl_wifi_top.config(
                        text=('WIFI' if getattr(self, '_glass', False) else ''))
            else:
                col = ('#f85149' if sig < 30 else ('#ffa657' if sig < 60 else
                       ('#58a6ff' if getattr(self, '_glass', False)
                        else self.theme['val'])))
                self.lbl_wifi.config(text=f'{sig:3d}%', fg=col)
                if self.lbl_wifi_top is not None:
                    band = wi.get('band') or 'Wi-Fi'
                    self.lbl_wifi_top.config(
                        text=(f'WIFI · {band}'
                              if getattr(self, '_glass', False)
                              else band))
        if self.lbl_batt:
            b = self._slow.battery  # pre-fetched by _SlowPoller
            if b is not None:
                pct = int(b.percent)
                col = '#f85149' if pct <= 15 else ('#ffa657' if pct <= 30 else
                       ('#3fb950' if getattr(self, '_glass', False)
                        else self.theme['val']))
                plug = '⚡' if b.power_plugged else ''
                self.lbl_batt.config(text=f'{plug}{pct}%', fg=col)
                if b.power_plugged:
                    self._alert_fired['batt'] = False  # plugging in resolves it
                else:
                    self._perf_alert('batt', 100 - pct, 85, 75,
                                      PERF_ALERT_TITLE.get(self.lang, PERF_ALERT_TITLE['en'])['batt'],
                                      f'{pct}%')
        if self.lbl_gpu:
            g = self._gpu
            self._hist['gpu'].append(g if g is not None else 0.0)
            self._draw_spark(getattr(self, 'spark_gpu', None), self._hist['gpu'],
                             color=self.GLASS_COLORS['gpu'] if getattr(self, '_glass', False) else None)
            if (getattr(self, 'lbl_gpu_top', None) is None
                    and self.cfg.get('single_row_mode') == 'detail'
                    and self._gpu_mem is not None):
                # single row in 'detail' mode → VRAM used/total
                self.lbl_gpu.config(
                    text=self._used_total(self._gpu_mem, self._vram_total),
                    fg=self._load_color(g if g is not None else 0,
                                        self.GLASS_COLORS['gpu']))
            else:
                self.lbl_gpu.config(text=(f'{g:3.0f}%' if g is not None else '  —'),
                                    fg=self._load_color(g if g is not None else 0,
                                        self.GLASS_COLORS['gpu']))
            if getattr(self, 'lbl_gpu_top', None) is not None:
                if getattr(self, '_glass', False):
                    self.lbl_gpu_top.config(
                        text=('GPU · ' + self._glass_used_total(
                                  self._gpu_mem, self._vram_total, decimals=1)
                              if self._gpu_mem is not None else 'GPU'))
                else:
                    self.lbl_gpu_top.config(
                        text=(self._used_total(self._gpu_mem, self._vram_total)
                              if self._gpu_mem is not None else ''))
        if getattr(self, 'lbl_wx', None):
            w = self._weather
            _u = self.cfg.get('weather_unit', 'C')
            sym = 'K' if _u == 'K' else '°' + _u   # kelvin takes no degree sign
            if w:
                ic = self._wx_icons.get(weather_icon_name(w['code']))
                if ic is not None:
                    self.lbl_wx_icon.config(image=ic)
                self.lbl_wx.config(text=f"{w['temp']}{sym}")
                if getattr(self, 'lbl_wx_city', None) is not None:
                    self.lbl_wx_city.config(
                        text=str(w.get('city') or '')[:16])
            else:
                self.lbl_wx.config(text='—')
        # ── power label (CPU+GPU estimated watts) ──
        if getattr(self, 'lbl_power', None):
            # nvidia_w comes from _SlowPoller (no subprocess on main thread)
            gpu_util = self._gpu if self._gpu is not None else 0.0
            self._power = get_power_estimate(cpu, gpu_util,
                                             self._cpu_name_cached, self._gpu_name_cached,
                                             nvidia_w=self._slow.nvidia_w)
            p = self._power
            total = int(round(p.get('total') or 0))
            if self.lbl_power_top is not None:
                # stacked: total on top, GPU watts (if available) below
                # ':>3' keeps "  9 W"/" 45 W"/"120 W" the same width (no resize)
                self.lbl_power_top.config(text=f'{total:>3} W')
                gpu_w = p.get('gpu')
                # "16 g" read like grams; and with no GPU reading this used to
                # print the source's internal name ("estimate") on the bar
                detail = f'GPU {int(round(gpu_w))}W' if gpu_w is not None else ''
                self.lbl_power.config(text=detail)
            else:
                self.lbl_power.config(text=f'{total:>3} W')
        # (reschedule happens in the _update() wrapper above, in a finally-like
        # path so a failing tick can't freeze the loop)

    # ── drag ───────────────────────────────────────────────────────────
    def _drag_start(self, e):
        if self.cfg.get('locked'): return
        # the press must land on the BAR itself — never trust events that
        # bubbled in from elsewhere (e.g. a dialog that got rebind-ed once)
        self._drag_armed = True
        self._dx, self._dy = e.x, e.y; self._dragging = False
    def _drag_move(self, e):
        if self.cfg.get('locked'): return
        if not getattr(self, '_drag_armed', False):
            return   # no valid press on the bar → ignore orphan motion
        wa_bottom, taskbar_h, screen_w = get_taskbar_info()
        w = self.root.winfo_width(); h = self.root.winfo_height()
        bx, by = self._bar_screen_xy()
        x = bx + e.x - self._dx
        y = by + e.y - self._dy
        # In 'above' mode never enter the taskbar dead zone; in 'on taskbar'
        # mode the band is allowed (the bar is docked inside the taskbar).
        max_y = (wa_bottom + taskbar_h - h) if self.cfg.get('on_taskbar') else (wa_bottom - h - 1)
        x = min(max(0, x), max(0, screen_w - w))
        y = min(max(0, y), max(0, max_y))
        self._set_bar_pos(x, y)
        self._dragging = True

    def _drag_end(self, e):
        self._drag_armed = False
        if self.cfg.get('locked'): return
        if getattr(self, '_dragging', False):
            self._dragging = False
            wa_bottom, taskbar_h, screen_w = get_taskbar_info()
            w = self.root.winfo_width(); h = self.root.winfo_height()
            max_y = (wa_bottom + taskbar_h - h) if self.cfg.get('on_taskbar') else (wa_bottom - h - 1)
            bx, by = self._bar_screen_xy()
            self.cfg['free_pos'] = True
            self.cfg['pos_x'] = min(max(0, bx), max(0, screen_w - w))
            self.cfg['pos_y'] = min(max(0, by), max(0, max_y))
            save_config(self.cfg)
            # the background under the new position may differ — resample key
            self.root.after(300, self._adapt_key_color)

    # ── settings helpers ───────────────────────────────────────────────
    def _set(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    def _apply_rebuild(self):
        self._build_ui(); self._position(); self._update_once()

    def _update_once(self):
        # refresh values immediately after rebuild
        try: self.lbl_cpu and self.lbl_cpu.config(text='..')
        except Exception as _swallowed: _note('Widget._update_once', _swallowed)

    def _set_opacity(self, v):
        # Opacity is the DARK background's opacity; picking a value while
        # fully transparent means the user wants that dark bg back.
        self._set('opacity', v)
        if self.cfg.get('transparent_bg'):
            self._set('transparent_bg', False)
            self._apply_bg_mode(); self._pending_rebuild = True
        else:
            self.root.attributes('-alpha', v)

    def _set_scale(self, v):
        self._set('font_scale', v); self._pending_rebuild = True

    def _set_interval(self, v):
        self._set('interval', v)

    def _toggle_metric(self, key):
        # keep at least one visible
        all_keys = ('show_cpu','show_ram','show_net','show_disk','show_batt','show_gpu')
        others = [k for k in all_keys if k != key]
        if self.cfg.get(key) and not any(self.cfg.get(o) for o in others):
            return
        _trace(f'toggle_metric {key} -> {not self.cfg.get(key)}')
        self._set(key, not self.cfg.get(key))
        self._pending_rebuild = True
        if key == 'show_gpu' and self.cfg.get('show_gpu'):
            self.root.after(50, self._ensure_gpu_thread)

    def _set_theme(self, name):
        self._set('theme', name); self._pending_rebuild = True

    def _set_orientation(self, v):
        self._set('orientation', v); self._pending_rebuild = True

    def _toggle_sparklines(self):
        self._set('sparklines', not self.cfg.get('sparklines')); self._pending_rebuild = True

    def _toggle_detail(self, key):
        self._set(key, not self.cfg.get(key)); self._pending_rebuild = True

    # ── right-click menu ───────────────────────────────────────────────
    def _submenu(self, parent):
        return tk.Menu(parent, tearoff=0, bg='#161b22', fg='white',
                       activebackground='#21262d', font=('Segoe UI', 9))

    def _show_menu(self, e):
        self._popup_menu(e.x_root, e.y_root)

    def _popup_menu(self, px, py):
        c = self.cfg; t = self.t; ic = self._micons
        m = self._submenu(self.root)

        def cascade(icon, label, sub):
            m.add_cascade(label='  '+label, image=ic.get(icon),
                          compound='left', menu=sub)

        def item(icon, label, cmd):
            m.add_command(label='  '+label, image=ic.get(icon),
                          compound='left', command=cmd)

        # Metrics
        met = self._submenu(m)
        met.add_command(label=('☑ ' if c['show_cpu'] else '☐ ')+t('cpu'), command=lambda: self._toggle_metric('show_cpu'))
        met.add_command(label=('☑ ' if c['show_ram'] else '☐ ')+t('ram'), command=lambda: self._toggle_metric('show_ram'))
        met.add_command(label=('☑ ' if c['show_net'] else '☐ ')+t('net'), command=lambda: self._toggle_metric('show_net'))
        met.add_command(label=('☑ ' if c.get('show_gpu') else '☐ ')+t('gpu'), command=lambda: self._toggle_metric('show_gpu'))
        met.add_command(label=('☑ ' if c.get('show_disk') else '☐ ')+t('disk'), command=lambda: self._toggle_metric('show_disk'))
        if self._has_batt:
            met.add_command(label=('☑ ' if c.get('show_batt') else '☐ ')+t('batt'), command=lambda: self._toggle_metric('show_batt'))
        cascade('metrics', t('metrics'), met)

        # Details (extra readouts)
        det = self._submenu(m)
        det.add_command(label=('☑ ' if c.get('cpu_freq') else '☐ ')+t('cpu_freq'),
                        command=lambda: self._toggle_detail('cpu_freq'))
        det.add_command(label=('☑ ' if c.get('ram_gb') else '☐ ')+t('ram_gb'),
                        command=lambda: self._toggle_detail('ram_gb'))
        cascade('metrics', t('details'), det)

        # Layout (orientation + stacked)
        lay = self._submenu(m)
        for key in ('horizontal','vertical'):
            lay.add_command(label=('● ' if c.get('orientation','horizontal')==key else '○ ')+t(key),
                            command=lambda k=key: self._set_orientation(k))
        lay.add_separator()
        lay.add_command(label=('☑ ' if c.get('stacked',True) else '☐ ')+t('stacked'),
                        command=lambda: self._toggle_detail('stacked'))
        cascade('position', t('layout'), lay)

        # Size
        sz = self._submenu(m)
        for key in ('small','normal','large'):
            sz.add_command(label=('● ' if c['font_scale']==key else '○ ')+t(key),
                           command=lambda k=key: self._set_scale(k))
        cascade('size', t('size'), sz)

        # Opacity
        op = self._submenu(m)
        for v, lab in ((0.5,'50%'),(0.7,'70%'),(0.85,'85%'),(1.0,'100%')):
            op.add_command(label=('● ' if abs(c['opacity']-v)<0.01 else '○ ')+lab,
                           command=lambda vv=v: self._set_opacity(vv))
        cascade('opacity', t('opacity'), op)

        # Refresh interval
        iv = self._submenu(m)
        for v, lab in ((500,'0.5s'),(1000,'1s'),(2000,'2s'),(5000,'5s')):
            iv.add_command(label=('● ' if c['interval']==v else '○ ')+lab,
                           command=lambda vv=v: self._set_interval(vv))
        cascade('clock', t('refresh'), iv)

        # Network unit
        nu = self._submenu(m)
        nu.add_command(label=('● ' if c['net_unit']=='bytes' else '○ ')+t('net_bytes'),
                       command=lambda: self._set_net_unit('bytes'))
        nu.add_command(label=('● ' if c['net_unit']=='bits' else '○ ')+t('net_bits'),
                       command=lambda: self._set_net_unit('bits'))
        cascade('globe', t('netunit'), nu)

        # Theme
        thm = self._submenu(m)
        for name in THEMES:
            thm.add_command(label=('● ' if c.get('theme','default')==name else '○ ')+name.capitalize(),
                            command=lambda nn=name: self._set_theme(nn))
        cascade('size', t('theme'), thm)

        # Language
        lng = self._submenu(m)
        for code in LANGS:
            lng.add_command(label=('● ' if self.lang==code else '○ ')+LANG_NAMES[code],
                            command=lambda cc=code: self._set_language(cc))
        cascade('language', t('language'), lng)

        m.add_separator()
        sp = ('☑ ' if c.get('sparklines') else '☐ ') + t('sparklines')
        m.add_command(label='  '+sp, image=ic.get('metrics'),
                      compound='left', command=self._toggle_sparklines)
        tb = ('☑ ' if c.get('transparent_bg') else '☐ ') + TRANSP_LABEL.get(self.lang, TRANSP_LABEL['en'])
        m.add_command(label='  '+tb, image=ic.get('opacity'),
                      compound='left', command=self._toggle_transparent)
        otb = ('☑ ' if c.get('on_taskbar') else '☐ ') + ONTASKBAR_LABEL.get(self.lang, ONTASKBAR_LABEL['en'])
        m.add_command(label='  '+otb, image=ic.get('position'),
                      compound='left', command=self._toggle_on_taskbar)
        item('refresh', t('reposition'), self._act_reposition)
        ft = ('☑ ' if c['follow_taskbar'] else '☐ ') + t('fullscreen')
        m.add_command(label='  '+ft, image=ic.get('fullscreen'),
                      compound='left', command=self._toggle_follow)
        st = ('☑ ' if is_startup_enabled() else '☐ ') + t('startup')
        m.add_command(label='  '+st, image=ic.get('power'),
                      compound='left', command=self._toggle_startup)
        m.add_separator()
        m.add_command(label='  ⭐  ' + self.t('rate'),
                      command=lambda: self.root.after(1, self._open_review))
        m.add_command(label='  💜  ' + DONATE_LABEL.get(self.lang, DONATE_LABEL['en']),
                      image=ic.get('heart'), compound='left',
                      command=lambda: self.root.after(1, self._show_donate))
        m.add_command(label=f'  {APP_NAME} v{VERSION}', image=ic.get('info'),
                      compound='left', state='disabled')
        item('close', t('close'), self.root.destroy)
        # The widget is an unfocused utility window — without forcing focus,
        # the popup menu won't appear. Force focus, then release the grab.
        try:
            self.root.focus_force()
        except Exception as _swallowed:
            _note('Widget._popup_menu', _swallowed)
        try:
            m.tk_popup(px, py)
        finally:
            m.grab_release()
        # The menu has now fully closed (tk_popup returned). It is safe to
        # rebuild the UI here — doing it inside the menu callback crashes Tk.
        self.root.after(1, self._process_pending)

    def _process_pending(self):
        if getattr(self, '_pending_rebuild', False):
            self._pending_rebuild = False
            self._rebuild()

    def _set_language(self, code):
        self.lang = code
        self._set('language', code)

    def _set_net_unit(self, v):
        self._set('net_unit', v)

    def _toggle_follow(self):
        self._set('follow_taskbar', not self.cfg['follow_taskbar'])

    def _toggle_on_taskbar(self):
        """Switch between sitting ON the taskbar and floating just above it."""
        self.cfg['on_taskbar'] = not self.cfg.get('on_taskbar')
        # snap to the clean default position for the chosen mode
        self.cfg['free_pos'] = False
        save_config(self.cfg)
        self._position()

    def _open_review(self):
        """Open the Microsoft Store review page for PulseDeck. Inside MSIX the
        deep link jumps straight to the rating dialog; otherwise it opens the
        Store product page (falling back to the web listing)."""
        pid = '9P128R4SVXLC'
        try:
            if _is_msix():
                os.startfile(f'ms-windows-store://review/?ProductId={pid}')
            else:
                os.startfile(f'ms-windows-store://pdp/?ProductId={pid}')
        except Exception:
            try:
                webbrowser.open(f'https://apps.microsoft.com/detail/{pid}')
            except Exception as _swallowed:
                _note('Widget._open_review', _swallowed)

    def _show_donate(self):
        """A small donation card with PayPal & Revolut buttons."""
        try:
            self._donate_impl()
        except Exception as _swallowed:
            _note('Widget._show_donate', _swallowed)

    def _donate_impl(self):
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.configure(bg='#161b22', highlightbackground='#30363d', highlightthickness=1)

        tk.Label(win, text='💜  ' + DONATE_LABEL.get(self.lang, DONATE_LABEL['en']),
                 fg='#ffffff', bg='#161b22', font=('Segoe UI', 13, 'bold'),
                 padx=20).pack(pady=(14, 4))
        tk.Label(win, text=DONATE_MSG.get(self.lang, DONATE_MSG['en']),
                 fg='#c9d1d9', bg='#161b22', font=('Segoe UI', 10),
                 justify='center', padx=20).pack(pady=(0, 12))

        btns = tk.Frame(win, bg='#161b22'); btns.pack(padx=20, pady=(0, 8))

        def open_link(url):
            try: webbrowser.open(url)
            except Exception as _swallowed: _note('Widget._donate_impl.open_link', _swallowed)

        def mkbtn(parent, text, bg, url):
            b = tk.Label(parent, text=text, fg='white', bg=bg,
                         font=('Segoe UI', 10, 'bold'), padx=18, pady=8,
                         cursor='hand2')
            b.pack(side='left', padx=6)
            b.bind('<Button-1>', lambda e: open_link(url))
            # subtle hover
            b.bind('<Enter>', lambda e: b.config(bg=bg))
            return b

        mkbtn(btns, 'PayPal',  '#0070ba', DONATE_PAYPAL)
        mkbtn(btns, 'Revolut', '#000000', DONATE_REVOLUT)

        close = tk.Label(win, text='✕', fg='#8b949e', bg='#161b22',
                         font=('Segoe UI', 11, 'bold'), cursor='hand2')
        close.place(relx=1.0, x=-10, y=8, anchor='ne')
        close.bind('<Button-1>', lambda e: win.destroy())

        win.update_idletasks()
        # centre the card above the widget
        ww = win.winfo_reqwidth(); wh = win.winfo_reqheight()
        sx = self.root.winfo_x()
        x = max(8, sx)
        y = max(8, self.root.winfo_y() - wh - 8)
        win.geometry(f'+{x}+{y}')
        win.bind('<Escape>', lambda e: win.destroy())

    def _toast(self, msg, ms=2200):
        """Small popup bubble shown just above the widget."""
        win = tk.Toplevel(self.root); win.overrideredirect(True)
        win.attributes('-topmost', True); win.configure(bg='#161b22')
        _icon, _sep, _rest = (msg or '').partition('  ')
        if _sep and _rest and len(_icon) <= 3 and not _icon.isascii():
            _row = tk.Frame(win, bg='#161b22'); _row.pack(padx=12, pady=6)
            _big_icon(_row, _icon, '#161b22', size=12).pack(side='left',
                                                            padx=(0, 6))
            tk.Label(_row, text=_rest, fg='white', bg='#161b22',
                     font=('Segoe UI', 10)).pack(side='left')
        else:
            tk.Label(win, text=msg, fg='white', bg='#161b22',
                     font=('Segoe UI', 10), padx=16, pady=10).pack()
        win.update_idletasks()
        bx, by = self._bar_screen_xy()
        win.geometry(f'+{bx}+{max(0, by - 44)}')
        win.after(ms, win.destroy)

    def _toggle_startup(self):
        enable = not is_startup_enabled()
        set_startup(enable)
        self._toast(self.t('toast_on') if enable else self.t('toast_off'))

    def run(self):
        self.root.mainloop()
        # Watchdog: docked inside the taskbar, our window dies WITH the
        # taskbar if Explorer crashes/restarts — the mainloop then ends
        # without the user having quit. Relaunch ourselves so the bar
        # reappears on the fresh taskbar (single-instance mutex is released
        # when this process exits).
        if not getattr(self, '_user_quit', False):
            try:
                # --relaunch: the new copy waits for this one to release the
                # single-instance mutex instead of exiting at once.
                # PYINSTALLER_RESET_ENVIRONMENT: without it a single-file
                # build's child inherits our _PYI_* variables, takes itself
                # for part of this instance and runs from OUR unpack folder -
                # the one being deleted - instead of unpacking a fresh copy.
                env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
                if getattr(sys, 'frozen', False):
                    subprocess.Popen([sys.executable, '--relaunch'], env=env)
                else:
                    subprocess.Popen([sys.executable, os.path.abspath(__file__), '--relaunch'],
                                     env=env)
            except Exception as _swallowed:
                _note('Widget.run', _swallowed)

if __name__ == '__main__':
    if already_running(wait=15.0 if '--relaunch' in sys.argv[1:] else 0.0):
        sys.exit(0)   # another copy is already on the taskbar
    sync_startup()    # keep auto-start path correct even if the .exe was moved
    Widget().run()
