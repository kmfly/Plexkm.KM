# -*- coding: utf-8 -*-
"""Startup cache gate and Plex playback-state bridge for plugin.video.plex_km.

WindowXML wall mode is opened from skin.estuary.km Home.xml.  This service keeps
library startup checks lightweight and also mirrors Kodi playback progress back
to PMS so Plex Continue Watching/onDeck stays in sync.
"""
from __future__ import absolute_import, unicode_literals

import sys
import time
import os
import re
import threading
import json
import hashlib
import traceback
try:
    from urllib.parse import urlparse
except Exception:
    from urlparse import urlparse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")


def _ensure_kodi_splash_disabled_v1737(reason="service_startup_v1737"):
    """Disable Kodi's core splash on the next application launch.

    Kodi draws its own splash before the skin and this add-on can start, so the
    current launch cannot be covered by PKM.  Persisting <splash>false</splash>
    in advancedsettings.xml removes that core logo from subsequent launches.
    Existing advancedsettings content is preserved by replacing or inserting
    only the direct splash element.  Invalid/nonstandard files are never
    overwritten.
    """
    path = ""
    try:
        path = xbmcvfs.translatePath("special://profile/advancedsettings.xml")
        exists = bool(path and os.path.exists(path))
        newline = "\n"
        if exists:
            with open(path, "r", encoding="utf-8-sig") as src:
                original = src.read()
            newline = "\r\n" if "\r\n" in original else "\n"
            if re.search(r"<splash\b[^>]*>\s*false\s*</splash\s*>", original, re.I | re.S):
                xbmc.log("[%s] PKM_KODI_SPLASH_DISABLED_V1737 changed=0 path=%s reason=%s" % (
                    ADDON_ID, path, reason), xbmc.LOGINFO)
                return True
            splash_pattern = re.compile(r"<splash\b[^>]*>.*?</splash\s*>", re.I | re.S)
            if splash_pattern.search(original):
                updated = splash_pattern.sub("<splash>false</splash>", original, count=1)
            else:
                close_match = re.search(r"</advancedsettings\s*>", original, re.I)
                open_match = re.search(r"<advancedsettings(?:\s[^>]*)?>", original, re.I)
                if not close_match or not open_match:
                    xbmc.log("[%s] PKM_KODI_SPLASH_DISABLE_SKIP_V1737 reason=invalid_advancedsettings path=%s" % (
                        ADDON_ID, path), xbmc.LOGWARNING)
                    return False
                insert_at = close_match.start()
                prefix = original[:insert_at]
                if prefix and not prefix.endswith(("\n", "\r")):
                    prefix += newline
                updated = prefix + "  <splash>false</splash>" + newline + original[insert_at:]
        else:
            parent = os.path.dirname(path)
            if parent and not os.path.isdir(parent):
                os.makedirs(parent)
            updated = (
                '<?xml version="1.0" encoding="UTF-8"?>' + newline +
                '<advancedsettings>' + newline +
                '  <splash>false</splash>' + newline +
                '</advancedsettings>' + newline
            )

        # Validate before touching the live file.  Comments/formatting are kept
        # in the written text; ElementTree is used only as a structural check.
        try:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(updated.encode("utf-8"))
            root_tag = str(root.tag or "").split("}")[-1].lower()
            if root_tag != "advancedsettings":
                raise ValueError("unexpected root %s" % root_tag)
        except Exception as exc:
            xbmc.log("[%s] PKM_KODI_SPLASH_DISABLE_SKIP_V1737 reason=xml_validation_failed err=%s path=%s" % (
                ADDON_ID, exc, path), xbmc.LOGWARNING)
            return False

        if exists:
            backup = path + ".pkm_v1737.bak"
            if not os.path.exists(backup):
                try:
                    with open(path, "rb") as src, open(backup, "wb") as dst:
                        dst.write(src.read())
                except Exception:
                    pass
        tmp_path = path + ".pkm_v1737.tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="") as dst:
            dst.write(updated)
        os.replace(tmp_path, path)
        xbmc.log("[%s] PKM_KODI_SPLASH_DISABLED_V1737 changed=1 applies=next_launch path=%s reason=%s" % (
            ADDON_ID, path, reason), xbmc.LOGINFO)
        return True
    except Exception as exc:
        try:
            if path:
                tmp_path = path + ".pkm_v1737.tmp"
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
        except Exception:
            pass
        xbmc.log("[%s] PKM_KODI_SPLASH_DISABLE_FAILED_V1737 err=%s path=%s reason=%s" % (
            ADDON_ID, exc, path, reason), xbmc.LOGWARNING)
        return False


def _clear_v1408_spinner_props(reason="service_startup_v1410"):
    try:
        win = xbmcgui.Window(10000)
        for name in (
            "PlexKM.Playback.FastSpinner",
            "PlexKM.Playback.FastSpinnerReason",
            "PlexKM.Playback.FastSpinnerAtMs",
            "PlexKM.Playback.FastSpinnerRatingKey",
            "PlexKM.SeekQuick.StallWatch",
            "PlexKM.SeekQuick.StallSpinner",
            "PlexKM.SeekQuick.StallCheckAtMs",
            "PlexKM.SeekQuick.StallClearAtMs",
            "PlexKM.SeekQuick.StallBaseSec",
            "PlexKM.Playback.ReturnFade",
            "PlexKM.Playback.ReturnFade.Stopping",
            "PlexKM.Playback.ReturnFade.Token",
            "PlexKM.Playback.ReturnFade.Source",
            "PlexKM.Playback.ReturnFade.StartedAtMs",
            "PlexKM.Playback.ReturnFade.FadeStartedAtMs",
            "PlexKM.Playback.ReturnFade.PauseHold",
            "PlexKM.Playback.ReturnFade.SuppressPreread",
            "PlexKM.Playback.BackStopRequested",
            "PlexKM.Playback.AttemptSeqV1545",
            "PlexKM.Playback.ActiveAttemptSeqV1545",
            "PlexKM.Playback.PostStopRefreshDeferredV1545",
            "PlexKM.Playback.ResolverTokenV1547",
            "PlexKM.Playback.ResolverPhaseV1547",
            "PlexKM.Playback.ResolverHandoffStopAtMsV1547",
            "PlexKM.Playback.ResolverAVStartedAtMsV1547",
            "PlexKM.Playback.ResolverTickHoldLoggedV1547",
        ):
            try:
                win.clearProperty(name)
            except Exception:
                pass
        xbmc.log("[%s] PKM_V1410_CLEAR_OLD_FAST_SPINNER_PROPS reason=%s" % (ADDON_ID, reason), xbmc.LOGINFO)
    except Exception:
        pass

try:
    from resources.lib import pkm_subtitle_font
except Exception:
    try:
        import pkm_subtitle_font
    except Exception:
        pkm_subtitle_font = None

try:
    from resources.lib import pkm_seek_quick
except Exception:
    try:
        import pkm_seek_quick
    except Exception:
        pkm_seek_quick = None


try:
    from resources.lib import pkm_notify
except Exception:
    try:
        import pkm_notify
    except Exception:
        pkm_notify = None

try:
    from resources.lib import pkm_spinner
except Exception:
    try:
        import pkm_spinner
    except Exception:
        pkm_spinner = None


def _register_subtitle_font_on_startup(reason="service_startup"):
    try:
        if not pkm_subtitle_font:
            xbmc.log("[%s][subtitle_font] subtitle_font_service_skip reason=helper_import_failed" % ADDON_ID, xbmc.LOGWARNING)
            return False
        if hasattr(pkm_subtitle_font, "register_saved_subtitle_font"):
            state = pkm_subtitle_font.register_saved_subtitle_font(reason=reason, allow_copy=True, apply_setting=True)
        else:
            state = pkm_subtitle_font.register_pkm_subtitle_font(reason=reason, allow_copy=True, apply_setting=True)
        xbmc.log("[%s][subtitle_font] subtitle_font_service_done ok=%s filename=%s saved_key=%s dst=%s copied=%s reason=%s" % (
            ADDON_ID,
            "1" if state.get("ok") else "0",
            state.get("filename", ""),
            state.get("saved_key", ""),
            state.get("dst", ""),
            "1" if state.get("copied") else "0",
            reason,
        ), xbmc.LOGINFO if state.get("ok") else xbmc.LOGWARNING)
        return bool(state.get("ok"))
    except Exception as exc:
        xbmc.log("[%s][subtitle_font] subtitle_font_service_failed reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
        return False

# v531: process-local shutdown flag. Kodi kills service.py if the invoker
# keeps Python/network work alive for more than a few seconds during app exit.
# This flag is data-service only; it does not control UI focus/navigation.
_SERVICE_STOP = threading.Event()
_SERVICE_STOP_LOGGED = [False]


def _bool_setting(key, default=True):
    try:
        value = ADDON.getSetting(key)
        if value == "":
            return default
        return value.lower() == "true"
    except Exception:
        return default




def _text_setting(key, default=""):
    try:
        value = ADDON.getSetting(key)
        if value is None:
            return default
        return str(value).strip()
    except Exception:
        return default


def _plex_config_ready():
    """Return True only after the user has completed the minimum Plex settings.

    Fresh installs have a default plex_url but an empty token.  Autostarting the
    WindowXML Home before the token is saved steals focus from Kodi's add-on
    settings dialog, so gate Home autostart on real connection settings.
    """
    plex_url = _text_setting("plex_url")
    plex_token = _text_setting("plex_token")
    if not plex_url or not plex_token:
        try:
            xbmc.log("[%s] AUTOSTART_HOME_SKIP reason=settings_incomplete url=%s token=%s" % (ADDON_ID, "1" if plex_url else "0", "1" if plex_token else "0"), xbmc.LOGINFO)
        except Exception:
            pass
        return False
    return True


def _server_host_key_v1310(url):
    try:
        text = str(url or "").strip()
        if not text:
            return ""
        if "://" not in text:
            text = "http://" + text
        parsed = urlparse(text)
        host = (getattr(parsed, "netloc", "") or "").strip().lower()
        if "@" in host:
            host = host.rsplit("@", 1)[-1]
        return host.rstrip("/")
    except Exception:
        return ""


def _current_server_identity_v1310():
    try:
        server = _text_setting("plex_url").rstrip("/")
        token = _text_setting("plex_token")
        host = _server_host_key_v1310(server)
        if not server or not token or not host:
            return {}
        sig = hashlib.sha1(("v1310|%s|%s" % (host, token)).encode("utf-8")).hexdigest()
        return {"signature": sig, "server_url": server, "server_host": host}
    except Exception:
        return {}


def _save_server_identity_to_state_v1310(core, reason=""):
    try:
        ident = _current_server_identity_v1310()
        if not ident or not core or not hasattr(core, "load_state") or not hasattr(core, "save_state"):
            return False
        state = core.load_state() or {}
        if not isinstance(state, dict):
            state = {}
        state["plex_server_signature_v1310"] = ident.get("signature", "")
        state["plex_server_url_v1310"] = ident.get("server_url", "")
        state["plex_server_host_v1310"] = ident.get("server_host", "")
        state["plex_server_identity_saved_at_v1310"] = int(time.time())
        state["plex_server_identity_reason_v1310"] = str(reason or "")
        core.save_state(state)
        xbmc.log("[%s] STARTUP_SERVER_IDENTITY_SAVE_V1310 reason=%s host=%s sig=%s" % (ADDON_ID, reason or "", ident.get("server_host", ""), (ident.get("signature", "")[:10] if ident.get("signature") else "")), xbmc.LOGINFO)
        return True
    except Exception as exc:
        xbmc.log("[%s] STARTUP_SERVER_IDENTITY_SAVE_FAILED_V1310 reason=%s err=%s" % (ADDON_ID, reason or "", exc), xbmc.LOGWARNING)
        return False


def _url_host_v1310(value):
    try:
        text = str(value or "").strip()
        if not (text.startswith("http://") or text.startswith("https://")):
            return ""
        host = _server_host_key_v1310(text)
        if host.startswith("metadata-static.plex.tv") or host.startswith("images.plex.tv"):
            return ""
        return host
    except Exception:
        return ""


def _db_has_foreign_server_urls_v1310(core, current_host):
    foreign = {}
    item_count = 0
    section_count = 0
    try:
        conn = core.init_db()
        try:
            try:
                item_count = int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] or 0)
            except Exception:
                item_count = 0
            try:
                section_count = int(conn.execute("SELECT COUNT(*) FROM sections").fetchone()[0] or 0)
            except Exception:
                section_count = 0
            if item_count <= 0 and section_count <= 0:
                return False, item_count, section_count, ""
            for query in (
                "SELECT thumb, art FROM items WHERE (thumb LIKE 'http%' OR art LIKE 'http%') LIMIT 240",
                "SELECT thumb, art FROM sections WHERE (thumb LIKE 'http%' OR art LIKE 'http%') LIMIT 80",
            ):
                try:
                    for row in conn.execute(query).fetchall():
                        for val in row:
                            host = _url_host_v1310(val)
                            if host and current_host and host != current_host:
                                foreign[host] = foreign.get(host, 0) + 1
                except Exception:
                    pass
        finally:
            conn.close()
    except Exception as exc:
        xbmc.log("[%s] STARTUP_SERVER_DB_HOST_SCAN_FAILED_V1310 err=%s" % (ADDON_ID, exc), xbmc.LOGWARNING)
        return False, item_count, section_count, ""
    sample = ",".join(["%s:%s" % (k, foreign[k]) for k in sorted(foreign.keys())[:4]])
    return bool(foreign), item_count, section_count, sample


def _server_switch_pending_active_v1310():
    try:
        win = xbmcgui.Window(10000)
        return (
            win.getProperty("PlexKM.Home.ServerSwitchPending") == "1"
            or win.getProperty("PlexKM.Settings.ServerSwitchPendingV1310") == "1"
        )
    except Exception:
        return False


def _set_startup_server_switch_pending_v1310(reason="", line1="Plex 서버 연결 확인 중", line2="라이브러리 정보를 확인합니다"):
    try:
        win = xbmcgui.Window(10000)
        win.setProperty("PlexKM.Home.ServerSwitchPending", "1")
        win.setProperty("PlexKM.Home.ServerSwitchPendingLine1", str(line1 or "Plex 서버 연결 확인 중"))
        win.setProperty("PlexKM.Home.ServerSwitchPendingLine2", str(line2 or "라이브러리 정보를 확인합니다"))
        win.setProperty("PlexKM.Home.ServerSwitchPendingReason", str(reason or "startup_server_switch_guard_v1310"))
        win.setProperty("PlexKM.Home.ServerSwitchPendingAt", str(int(time.time() * 1000)))
        win.setProperty("PlexKM.Settings.ServerSwitchPendingV1310", "1")
        win.setProperty("PlexKM.Settings.ServerSwitchPendingReasonV1310", str(reason or "startup_server_switch_guard_v1310"))
        try:
            if pkm_notify and hasattr(pkm_notify, "pkm_notice_set"):
                pkm_notify.pkm_notice_set("Plex 서버 확인 중", str(line1 or "Plex 서버 연결 확인 중"), str(line2 or "라이브러리 정보를 확인합니다"), sticky=True, force_replace=True)
        except Exception:
            pass
        xbmc.log("[%s] STARTUP_SERVER_SWITCH_PENDING_SET_V1310 reason=%s" % (ADDON_ID, reason or ""), xbmc.LOGINFO)
        return True
    except Exception as exc:
        xbmc.log("[%s] STARTUP_SERVER_SWITCH_PENDING_SET_FAILED_V1310 reason=%s err=%s" % (ADDON_ID, reason or "", exc), xbmc.LOGWARNING)
        return False


def _startup_server_switch_guard_v1310(core, monitor):
    if not core or not _plex_config_ready():
        return False
    try:
        ident = _current_server_identity_v1310()
        if not ident:
            return False
        state = core.load_state() if hasattr(core, "load_state") else {}
        if not isinstance(state, dict):
            state = {}
        stored_sig = str(state.get("plex_server_signature_v1310") or state.get("plex_server_signature") or "")
        reason = ""
        detail = ""
        if stored_sig and stored_sig != ident.get("signature", ""):
            reason = "startup_signature_mismatch_v1310"
            detail = "stored=%s current=%s" % (stored_sig[:10], ident.get("signature", "")[:10])
        else:
            stale, item_count, section_count, sample = _db_has_foreign_server_urls_v1310(core, ident.get("server_host", ""))
            if stale:
                reason = "startup_db_host_mismatch_v1310"
                detail = "items=%d sections=%d current=%s foreign=%s" % (item_count, section_count, ident.get("server_host", ""), sample)
            elif not stored_sig:
                _save_server_identity_to_state_v1310(core, reason="startup_adopt_existing_cache_v1310")
        if not reason:
            xbmc.log("[%s] STARTUP_SERVER_SWITCH_GUARD_OK_V1310 host=%s sig=%s" % (ADDON_ID, ident.get("server_host", ""), ident.get("signature", "")[:10]), xbmc.LOGINFO)
            return False
        _set_startup_server_switch_pending_v1310(reason=reason, line1="Plex 서버 연결 확인 중", line2="라이브러리 정보를 확인합니다")
        xbmc.log("[%s] STARTUP_SERVER_SWITCH_GUARD_TRIGGER_V1310 reason=%s %s" % (ADDON_ID, reason, detail), xbmc.LOGWARNING)
        def _worker():
            try:
                if monitor.waitForAbort(0.2) or _service_stopping(monitor):
                    return
                try:
                    from resources.lib import pkm_settings_flow
                except Exception:
                    import pkm_settings_flow
                try:
                    if hasattr(pkm_settings_flow, "_set_server_switch_pending_v1310"):
                        pkm_settings_flow._set_server_switch_pending_v1310(True, reason=reason)
                    if hasattr(pkm_settings_flow, "_probe_plex_after_connection_setting"):
                        pkm_settings_flow._probe_plex_after_connection_setting(reason=reason, server_changed=True)
                        xbmc.log("[%s] STARTUP_SERVER_SWITCH_PROBE_START_V1310 reason=%s" % (ADDON_ID, reason), xbmc.LOGINFO)
                except Exception as exc:
                    xbmc.log("[%s] STARTUP_SERVER_SWITCH_PROBE_FAILED_V1310 reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
            except Exception as exc:
                xbmc.log("[%s] STARTUP_SERVER_SWITCH_WORKER_FAILED_V1310 reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
        t = threading.Thread(target=_worker, name="PlexKMStartupServerSwitchGuardV1310")
        t.daemon = True
        t.start()
        return True
    except Exception as exc:
        xbmc.log("[%s] STARTUP_SERVER_SWITCH_GUARD_FAILED_V1310 err=%s" % (ADDON_ID, exc), xbmc.LOGWARNING)
        return False


def _settings_dialog_active():
    try:
        return bool(
            xbmc.getCondVisibility("Window.IsActive(addonsettings)")
            or xbmc.getCondVisibility("System.HasModalDialog")
        )
    except Exception:
        return False


def _request_service_stop(reason=""):
    try:
        _SERVICE_STOP.set()
    except Exception:
        pass
    try:
        _set_service_window_stopping(True)
        _set_service_stopping(True)
    except Exception:
        pass
    try:
        if not _SERVICE_STOP_LOGGED[0]:
            _SERVICE_STOP_LOGGED[0] = True
            xbmc.log("[%s] SERVICE_STOP_REQUEST reason=%s" % (ADDON_ID, str(reason or "")), xbmc.LOGINFO)
    except Exception:
        pass


def _set_service_window_stopping(value):
    # v517: diagnostic/shutdown flag only.  No UI focus or navigation control.
    try:
        xbmcgui.Window(10000).setProperty("PlexKM.ServiceStopping", "1" if value else "0")
    except Exception:
        pass


def _load_core():
    addon_dir = ADDON.getAddonInfo("path")
    if addon_dir and addon_dir not in sys.path:
        sys.path.insert(0, addon_dir)
    import default as plex_km_default
    return plex_km_default


class PlexKMPlaybackMonitor(xbmc.Player):
    """Push Kodi playback state to Plex.

    Kodi plays the direct Plex media URL after default.py resolves action=play.
    Direct playback alone does not guarantee PMS receives progress updates, so
    this monitor sends /:/timeline updates using the ratingKey saved by play_item().
    """

    def __init__(self, core, monitor):
        xbmc.Player.__init__(self)
        self.core = core
        self.monitor = monitor
        self.rating_key = ""
        self._active = False
        self._last_push_ms = 0
        self._last_pos_ms = 0
        self._last_duration_ms = 0
        self._lock = threading.Lock()
        self._shutting_down = False
        self._pause_preread_thread = None
        self._pause_preread_started_ms = 0

    def _window(self):
        return xbmcgui.Window(10000)

    def _resolver_pre_avstarted_v1547(self):
        """Return resolver-opening context before the real AV session exists.

        Kodi emits a short onPlayBackStarted -> onPlayBackStopped pair while a
        plugin:// URL is handed from PlayMedia to setResolvedUrl.  That pair is
        a resolver boundary, not the movie session.  It must never enter the
        Plex playstate tracker.  The real session starts only at onAVStarted.
        """
        try:
            win = self._window()
            phase = win.getProperty("PlexKM.Playback.ResolverPhaseV1547") or ""
            source = win.getProperty("PlexKM.Playback.NativeOpening.Source") or ""
            token = win.getProperty("PlexKM.Playback.ResolverTokenV1547") or ""
            native_token = win.getProperty("PlexKM.Playback.NativeOpening.Token") or ""
            if win.getProperty("PlexKM.Playback.BackStopRequested") == "1":
                return False
            if win.getProperty("PlexKM.Playback.OpeningActive") != "1":
                return False
            if win.getProperty("PlexKM.Playback.NativeOpening.Pending") != "1":
                return False
            if source != "info_playmedia_native_v1454_locked":
                return False
            if not token or token != native_token:
                return False
            return phase in ("armed", "resolver_started", "handoff_stop_blocked")
        except Exception:
            return False

    def _clear_resolver_phase_v1547(self, reason=""):
        try:
            win = self._window()
            token = win.getProperty("PlexKM.Playback.ResolverTokenV1547") or ""
            for key in (
                "PlexKM.Playback.ResolverTokenV1547",
                "PlexKM.Playback.ResolverPhaseV1547",
                "PlexKM.Playback.ResolverHandoffStopAtMsV1547",
                "PlexKM.Playback.ResolverAVStartedAtMsV1547",
                "PlexKM.Playback.ResolverTickHoldLoggedV1547",
            ):
                try:
                    win.clearProperty(key)
                except Exception:
                    pass
            xbmc.log("[%s] PLAYBACK_RESOLVER_PHASE_CLEAR_V1547 reason=%s token=%s" % (ADDON_ID, reason or "", token), xbmc.LOGINFO)
        except Exception:
            pass

    def _read_pending_rating_key(self):
        try:
            return self._window().getProperty("PlexKM.NowPlaying.RatingKey") or self._window().getProperty("PlexKM.MainPlaybackRatingKey") or ""
        except Exception:
            return ""

    def _read_pending_expected_resume_ms(self):
        try:
            return max(0, int(float(self._window().getProperty("PlexKM.NowPlaying.ExpectedResumeMs") or 0)))
        except Exception:
            return 0

    def _pending_nowplaying_age_ms(self):
        try:
            started = int(float(self._window().getProperty("PlexKM.NowPlaying.StartedAtMs") or 0))
            if started <= 0:
                started_s = int(float(self._window().getProperty("PlexKM.NowPlaying.StartedAt") or 0))
                started = started_s * 1000 if started_s > 0 else 0
            return max(0, int(time.time() * 1000) - started) if started > 0 else 999999
        except Exception:
            return 999999

    def _resume_seek_pending_unverified_v1551(self):
        """True while a resume playback has not reached its requested position.

        A cold different-file switch can report onAVStarted while Kodi is still at
        0 seconds.  During that window PKM must not start the linear pre-reader,
        because its extra HTTP Range reader competes with Kodi's own resume seek.
        """
        try:
            e = self._read_pending_expected_resume_ms()
            if e < 60000:
                return False
            if self._pending_nowplaying_age_ms() > 45000:
                return False
            try:
                if not self.isPlayingVideo():
                    return False
            except Exception:
                return False
            p, d = self._player_times_ms()
            if int(d or 0) <= 0:
                return True
            return bool(int(p or 0) > int(e) + 120000 or int(p or 0) + 30000 < int(e))
        except Exception:
            return False

    def _apply_expected_resume_seek_v1506(self, rating_key, reason, pos_ms, duration_ms, expected_ms, age_ms):
        """v1553: service-layer automatic resume seek is permanently disabled.

        Resume belongs to the Kodi-native PlayMedia(plugin://...) + setResolvedUrl
        handoff. The resolver supplies StartOffset, ResumeTime, TotalTime and the
        InfoTagVideo resume point before VideoPlayer opens the Plex part. This
        monitor only verifies the resulting position; it must never call
        self.seekTime() to manufacture resume after playback has started.
        """
        try:
            win = self._window()
            if win.getProperty("PlexKM.NowPlaying.NativeResumeWaitLoggedV1553") != "1":
                win.setProperty("PlexKM.NowPlaying.NativeResumeWaitLoggedV1553", "1")
                xbmc.log("[%s] PKM_NATIVE_RESUME_VERIFY_ONLY_V1553 rating_key=%s event=%s pos=%s expected=%s duration=%s age_ms=%s action=no_seek_wait_for_kodi_native_resume" % (
                    ADDON_ID, rating_key, reason, max(0, int(pos_ms or 0)), max(0, int(expected_ms or 0)), max(0, int(duration_ms or 0)), max(0, int(age_ms or 0))
                ), xbmc.LOGINFO)
        except Exception:
            pass
        return False

    def _looks_like_stale_player_position(self, rating_key, reason, pos_ms, duration_ms, expected_ms, age_ms):
        try:
            p = max(0, int(pos_ms or 0))
            d = max(0, int(duration_ms or 0))
            e = max(0, int(expected_ms or 0))
            age = max(0, int(age_ms or 0))
            win = self._window()
            if d > 0 and e > 0:
                mismatch = bool(p > e + 120000 or p + 30000 < e)
                if not mismatch:
                    had_pending_seek = win.getProperty("PlexKM.NowPlaying.ResumeSeekPendingV1548") == "1"
                    waiting_cover = win.getProperty("PlexKM.Playback.NativeOpening.WaitResumeV1551") == "1"
                    if had_pending_seek or waiting_cover:
                        attempts = win.getProperty("PlexKM.NowPlaying.ResumeSeekAttemptsV1548") or "0"
                        xbmc.log("[%s] PKM_NATIVE_RESUME_VERIFIED_V1553 rating_key=%s event=%s pos=%s expected=%s duration=%s age_ms=%s attempts=%s native_position=1 auto_seek=0 preread_release=%s spinner_release=%s" % (ADDON_ID, rating_key, reason, p, e, d, age, attempts, "1" if had_pending_seek else "0", "1" if waiting_cover else "0"), xbmc.LOGINFO)
                        win.clearProperty("PlexKM.NowPlaying.ResumeSeekPendingV1548")
                        win.clearProperty("PlexKM.NowPlaying.ResumeSeekCachingHoldLoggedV1551")
                        win.clearProperty("PlexKM.NowPlaying.NativeResumeWaitLoggedV1553")
                        if waiting_cover:
                            try:
                                self._clear_native_opening_spinner_v1415(reason="resume_verified_v1551", force=True)
                            except Exception:
                                pass
                        try:
                            self._cancel_auto_preread_v1449(reason="native_resume_verified_v1635_playback_owns_network")
                            xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=native_resume_verified_v1553 state=playing policy=pause_only_single_http_reader" % ADDON_ID, xbmc.LOGINFO)
                        except Exception:
                            pass
                    return False
                requested = self._apply_expected_resume_seek_v1506(rating_key, reason, p, d, e, age)
                attempts = win.getProperty("PlexKM.NowPlaying.ResumeSeekAttemptsV1548") or "0"
                if age <= 15000:
                    xbmc.log("[%s] PLAYSTATE_TRACK_START_DEFER reason=stale_position_guard_v1548 event=%s rating_key=%s pos=%s duration=%s expected=%s age_ms=%s native_resume_wait=1 auto_seek=0 attempts=%s" % (ADDON_ID, reason, rating_key, p, d, e, age, attempts), xbmc.LOGINFO)
                elif win.getProperty("PlexKM.NowPlaying.ResumeSeekMismatchHoldLoggedV1548") != "1":
                    win.setProperty("PlexKM.NowPlaying.ResumeSeekMismatchHoldLoggedV1548", "1")
                    xbmc.log("[%s] PLAYSTATE_TRACK_START_HOLD_V1548 reason=native_resume_position_not_verified event=%s rating_key=%s pos=%s duration=%s expected=%s age_ms=%s attempts=%s action=no_seek_do_not_accept_zero_do_not_overwrite_resume" % (ADDON_ID, reason, rating_key, p, d, e, age, attempts), xbmc.LOGWARNING)
                return True
            if age <= 8000 and d > 0 and e <= 0 and p > 60000:
                xbmc.log("[%s] PLAYSTATE_TRACK_START_DEFER reason=stale_position_guard event=%s rating_key=%s pos=%s duration=%s expected=0 age_ms=%s" % (ADDON_ID, reason, rating_key, p, d, age), xbmc.LOGINFO)
                return True
        except Exception:
            pass
        return False

    def _clear_pending_properties(self):
        try:
            win = self._window()
            win.clearProperty("PlexKM.NowPlaying.RatingKey")
            win.clearProperty("PlexKM.NowPlaying.PartKey")
            win.clearProperty("PlexKM.NowPlaying.StartedAt")
            win.clearProperty("PlexKM.NowPlaying.StartedAtMs")
            win.clearProperty("PlexKM.NowPlaying.ExpectedResumeMs")
            win.clearProperty("PlexKM.NowPlaying.ExpectedDurationMs")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekAppliedV1506")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekAppliedAtMs")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekAttemptsV1548")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekSingleSentLoggedV1552")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekLastAtMsV1548")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekPendingV1548")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekExhaustedLoggedV1548")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekMismatchHoldLoggedV1548")
            win.clearProperty("PlexKM.NowPlaying.ResumeSeekCachingHoldLoggedV1551")
            win.clearProperty("PlexKM.NowPlaying.NativeResumeWaitLoggedV1553")
            win.clearProperty("PlexKM.Playback.NativeOpening.WaitResumeV1551")
            win.clearProperty("PlexKM.Playback.NativeOpening.ResumeVerifiedHoldV1551")
            win.clearProperty("PlexKM.Player.Title")
            win.clearProperty("PlexKM.Player.Meta")
            win.clearProperty("PlexKM.Player.Year")
            win.clearProperty("PlexKM.Player.Runtime")
            win.clearProperty("PlexKM.PendingSubtitle.RatingKey")
            win.clearProperty("PlexKM.PendingSubtitle.Url")
            win.clearProperty("PlexKM.PendingSubtitle.Label")
            win.clearProperty("PlexKM.PendingSubtitle.Source")
            win.clearProperty("PlexKM.PendingSubtitle.SetAt")
            win.clearProperty("PlexKM.PendingSubtitle.Attempt")
            win.clearProperty("PlexKM.PendingSubtitle.Done")
            win.clearProperty("PlexKM.PendingSubtitle.InternalAttempt")
            win.clearProperty("PlexKM.PendingSubtitle.InternalDone")
            win.clearProperty("PlexKM.Playback.NativeOpening")
            win.clearProperty("PlexKM.Playback.NativeOpening.Pending")
            win.clearProperty("PlexKM.Playback.NativeOpening.HoldClear")
            win.clearProperty("PlexKM.Playback.OpeningActive")
            win.clearProperty("PlexKM.Playback.OpeningRatingKey")
            win.clearProperty("PlexKM.Playback.NativeOpening.RatingKey")
            win.clearProperty("PlexKM.Playback.NativeOpening.Token")
            win.clearProperty("PlexKM.Playback.NativeOpening.Source")
            win.clearProperty("PlexKM.Playback.NativeOpening.ArmedAtMs")
            win.clearProperty("PlexKM.Playback.NativeOpening.ShownAtMs")
            win.clearProperty("PlexKM.Playback.ResolverTokenV1547")
            win.clearProperty("PlexKM.Playback.ResolverPhaseV1547")
            win.clearProperty("PlexKM.Playback.ResolverHandoffStopAtMsV1547")
            win.clearProperty("PlexKM.Playback.ResolverAVStartedAtMsV1547")
            win.clearProperty("PlexKM.Playback.ResolverTickHoldLoggedV1547")
        except Exception:
            pass

    def _clear_native_opening_spinner_v1415(self, reason="", force=False):
        try:
            win = self._window()
            token = win.getProperty("PlexKM.Playback.NativeOpening.Token") or ""
            rk = win.getProperty("PlexKM.Playback.NativeOpening.RatingKey") or ""
            visible = win.getProperty("PlexKM.Playback.NativeOpening") == "1"
            pending = win.getProperty("PlexKM.Playback.NativeOpening.Pending") == "1"
            if not visible and not pending:
                return

            def _clear_all(_reason, _token, _rk):
                try:
                    w = xbmcgui.Window(10000)
                    if _token and w.getProperty("PlexKM.Playback.NativeOpening.Token") != _token:
                        return
                    w.clearProperty("PlexKM.Playback.NativeOpening")
                    w.clearProperty("PlexKM.Playback.NativeOpening.Pending")
                    w.clearProperty("PlexKM.Playback.NativeOpening.HoldClear")
                    w.clearProperty("PlexKM.Playback.NativeOpening.WaitResumeV1551")
                    w.clearProperty("PlexKM.Playback.NativeOpening.ResumeVerifiedHoldV1551")
                    w.clearProperty("PlexKM.Playback.OpeningActive")
                    w.clearProperty("PlexKM.Playback.OpeningRatingKey")
                    w.clearProperty("PlexKM.Playback.NativeOpening.RatingKey")
                    w.clearProperty("PlexKM.Playback.NativeOpening.Token")
                    w.clearProperty("PlexKM.Playback.NativeOpening.Source")
                    w.clearProperty("PlexKM.Playback.NativeOpening.ArmedAtMs")
                    w.clearProperty("PlexKM.Playback.NativeOpening.ShownAtMs")
                    xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_CLEAR_V1551 reason=%s rating_key=%s token=%s" % (ADDON_ID, _reason or "", _rk, _token), xbmc.LOGINFO)
                except Exception:
                    pass

            # v1551: onAVStarted is not proof that a resume movie has reached its
            # requested position. Keep the opaque spinner for a cold different
            # file until actual getTime() verifies the resume point.
            if not force and reason == "onAVStarted" and self._read_pending_expected_resume_ms() >= 60000:
                win.setProperty("PlexKM.Playback.NativeOpening.WaitResumeV1551", "1")
                xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_WAIT_RESUME_V1551 reason=onAVStarted rating_key=%s token=%s expected=%s action=keep_cover_until_verified" % (ADDON_ID, rk, token, self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
                return

            if force:
                if win.getProperty("PlexKM.Playback.NativeOpening.ResumeVerifiedHoldV1551") == "1":
                    return
                win.setProperty("PlexKM.Playback.NativeOpening.ResumeVerifiedHoldV1551", "1")
                xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_RESUME_VERIFIED_HOLD_V1551 reason=%s rating_key=%s token=%s hold_ms=200" % (ADDON_ID, reason or "", rk, token), xbmc.LOGINFO)
                try:
                    import threading
                    def _verified_delayed():
                        xbmc.sleep(200)
                        _clear_all(reason or "resume_verified_v1551", token, rk)
                    threading.Thread(target=_verified_delayed, daemon=True).start()
                except Exception:
                    xbmc.sleep(200)
                    _clear_all(reason or "resume_verified_v1551", token, rk)
                return

            if visible:
                if win.getProperty("PlexKM.Playback.NativeOpening.HoldClear") != "1":
                    win.setProperty("PlexKM.Playback.NativeOpening.HoldClear", "1")
                    xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_HOLD_V1497 reason=%s rating_key=%s token=%s hold_ms=350" % (ADDON_ID, reason or "", rk, token), xbmc.LOGINFO)
                    try:
                        import threading
                        def _delayed():
                            xbmc.sleep(350)
                            _clear_all(reason or "hold_350ms", token, rk)
                        threading.Thread(target=_delayed, daemon=True).start()
                    except Exception:
                        xbmc.sleep(350)
                        _clear_all(reason or "hold_350ms", token, rk)
                return

            _clear_all((reason or "") + "_fast_skip", token, rk)
            xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_FAST_SKIP_V1419 reason=%s rating_key=%s token=%s" % (ADDON_ID, reason or "", rk, token), xbmc.LOGINFO)
        except Exception:
            pass

    def _player_times_ms(self):
        pos_ms = self._last_pos_ms
        duration_ms = self._last_duration_ms
        try:
            if self.isPlayingVideo():
                pos_ms = int(float(self.getTime() or 0) * 1000.0)
        except Exception:
            pass
        try:
            if self.isPlayingVideo():
                duration_ms = int(float(self.getTotalTime() or 0) * 1000.0)
        except Exception:
            pass
        self._last_pos_ms = max(0, int(pos_ms or 0))
        self._last_duration_ms = max(0, int(duration_ms or 0))
        return self._last_pos_ms, self._last_duration_ms

    def _is_near_end(self, pos_ms, duration_ms):
        try:
            p = int(pos_ms or 0)
            d = int(duration_ms or 0)
            return d > 0 and (p >= max(0, d - 15000) or (float(p) / float(d)) >= 0.90)
        except Exception:
            return False

    def _mark_update_done(self, rating_key, success=True, error_text=""):
        try:
            win = xbmcgui.Window(10000)
            win.setProperty("PlexKM.PlayStateDirty", "1")
            win.setProperty("PlexKM.PlayStateDirtyRatingKey", str(rating_key or ""))
            now_ms = str(int(time.time() * 1000))
            win.setProperty("PlexKM.PlayStateRefreshDoneAt", now_ms)
            # v1632: do not dispatch a Home DataRefresh worker from playback stop.
            # The old signal was converted into global PlexUpdate dirty and rebuilt
            # the complete Home stack while the first sidebar key was being handled.
            # Queue a Home-only Continue Watching refresh for the next natural Home
            # entry; the current completed scene remains immediately navigable.
            try:
                if rating_key:
                    win.setProperty("PlexKM.Playback.PostStopHomeRefreshPendingV1632", "1")
                    win.setProperty("PlexKM.Playback.PostStopHomeRefreshRatingKeyV1632", str(rating_key or ""))
                    win.setProperty("PlexKM.Playback.PostStopHomeRefreshTokenV1632", "playstate:%s:%s" % (rating_key, now_ms))
                    win.clearProperty("PlexKM.Home.DataRefreshReason")
                    win.clearProperty("PlexKM.Home.DataRefreshToken")
                    xbmc.log("[%s] PLAYSTATE_HOME_REFRESH_QUEUE_V1632 rating_key=%s token=playstate:%s:%s immediate_home_rebuild=0" % (
                        ADDON_ID, rating_key, rating_key, now_ms
                    ), xbmc.LOGINFO)
            except Exception:
                pass
            if success:
                win.clearProperty("PlexKM.PlayStateUpdateFailed")
            else:
                win.setProperty("PlexKM.PlayStateUpdateFailed", str(error_text or "1"))
            win.clearProperty("PlexKM.PlayStateUpdatePending")
            win.clearProperty("PlexKM.PlayStatePendingRatingKey")
            win.clearProperty("PlexKM.PlayStatePendingStartedAt")
        except Exception:
            pass

    def _async_push(self, state, pos_ms=None, duration_ms=None, refresh_after=False, mark_watched=False, shutdown=False):
        # v531: never start network/timeline worker while Kodi is shutting down.
        # The service must return quickly; Plex will keep the last already-sent state.
        if shutdown or self._shutting_down or _service_stopping(self.monitor):
            try:
                xbmc.log("[%s] PLAYSTATE_ASYNC_SKIP reason=service_stopping state=%s" % (ADDON_ID, state), xbmc.LOGINFO)
            except Exception:
                pass
            return
        rating_key = self.rating_key or self._read_pending_rating_key()
        if not rating_key:
            return
        if pos_ms is None or duration_ms is None:
            pos_ms, duration_ms = self._player_times_ms()

        def _run():
            try:
                if self._shutting_down or _service_stopping(self.monitor):
                    return
                ok = self.core.plex_timeline(rating_key, state=state, time_ms=pos_ms, duration_ms=duration_ms, context="playback")
                if shutdown:
                    # Kodi is exiting.  Never block shutdown for PMS commit/read-back;
                    # the final timeline push is fire-and-forget and daemon-threaded.
                    try:
                        xbmc.log("[%s] PLAYSTATE_SHUTDOWN_FAST_EXIT rating_key=%s state=%s" % (ADDON_ID, rating_key, state), xbmc.LOGINFO)
                    except Exception:
                        pass
                    return
                if refresh_after:
                    if mark_watched:
                        self.core.plex_scrobble(rating_key, reason="playback_ended")
                        try:
                            self.core.clear_local_resume_state(rating_key, reason="watched")
                        except Exception:
                            pass
                    elif pos_ms and duration_ms and not self._is_near_end(pos_ms, duration_ms):
                        # Do NOT unscrobble on every partial stop.  On some PMS builds
                        # /:/unscrobble also clears the freshly saved resume position,
                        # which keeps the item out of onDeck.  Instead keep a tiny local
                        # resume sidecar so Kodi Home updates immediately while PMS catches up.
                        try:
                            pct = (float(pos_ms) / float(duration_ms) * 100.0) if duration_ms else 0.0
                        except Exception:
                            pct = 0.0
                        try:
                            xbmc.log("[%s] PLAYSTATE_PARTIAL_STOP_SAVE_REQUEST rating_key=%s pos=%s duration=%s pct=%.2f" % (ADDON_ID, rating_key, pos_ms, duration_ms, pct), xbmc.LOGINFO)
                            saved = self.core.record_local_resume_state(rating_key, time_ms=pos_ms, duration_ms=duration_ms, reason="partial_stop")
                            xbmc.log("[%s] PLAYSTATE_PARTIAL_STOP_SAVE_RESULT rating_key=%s saved=%s" % (ADDON_ID, rating_key, "1" if saved else "0"), xbmc.LOGINFO)
                        except Exception as exc:
                            xbmc.log("[%s] PLAYSTATE_PARTIAL_STOP_SAVE_FAILED rating_key=%s error=%s" % (ADDON_ID, rating_key, exc), xbmc.LOGWARNING)
                    # Give PMS a short moment to commit viewOffset/viewCount before pulling it back.
                    xbmc.sleep(650)
                    refreshed = self.core.refresh_item_state_from_plex(rating_key, reason="playback_%s" % state)
                    self._mark_update_done(rating_key, success=bool(ok or refreshed))
            except Exception as exc:
                try:
                    xbmc.log("[%s] PLAYSTATE_ASYNC_FAILED state=%s rating_key=%s error=%s" % (ADDON_ID, state, rating_key, exc), xbmc.LOGWARNING)
                except Exception:
                    pass
                if refresh_after:
                    self._mark_update_done(rating_key, success=False, error_text=str(exc))

        t = threading.Thread(target=_run, name="PlexKMPlayStatePush")
        t.daemon = True
        t.start()

    def _jsonrpc(self, method, params=None):
        try:
            payload = {"jsonrpc": "2.0", "id": 1, "method": method}
            if params is not None:
                payload["params"] = params
            raw = xbmc.executeJSONRPC(json.dumps(payload))
            return json.loads(raw or "{}")
        except Exception:
            return {}

    def _is_korean_subtitle_entry(self, stream):
        try:
            vals = []
            if isinstance(stream, dict):
                for key in ("language", "lang", "name", "label", "title"):
                    v = stream.get(key)
                    if v:
                        vals.append(str(v).lower())
            else:
                vals.append(str(stream or "").lower())
            joined = " ".join(vals)
            return ("kor" in joined) or ("korean" in joined) or ("한국" in joined) or (joined.strip() == "ko")
        except Exception:
            return False

    def _internal_subtitle_label(self, stream, index):
        try:
            lang = ""
            name = ""
            codec = ""
            if isinstance(stream, dict):
                lang = str(stream.get("language") or stream.get("lang") or "")
                name = str(stream.get("name") or stream.get("label") or "")
                codec = str(stream.get("codec") or stream.get("format") or "")
            label = "한국어" if self._is_korean_subtitle_entry(stream) else (lang or name or ("자막 %s" % (int(index) + 1)))
            if codec:
                label = "%s (내장 %s)" % (label, codec.upper())
            else:
                label = "%s (내장)" % label
            return label
        except Exception:
            return "한국어 (내장)"

    def _apply_internal_korean_default_subtitle(self, reason="tick"):
        """Fallback policy when no Plex external Korean subtitle was pending.

        User policy: external Korean subtitles win first; when no external Korean
        was found, select a Korean internal/muxed subtitle automatically.
        """
        try:
            if self._shutting_down or _service_stopping(self.monitor):
                return False
            if not self.isPlayingVideo():
                return False
            win = self._window()
            if win.getProperty("PlexKM.PendingSubtitle.InternalDone") == "1":
                return False
            attempt = int(win.getProperty("PlexKM.PendingSubtitle.InternalAttempt") or "0")
            if attempt >= 3:
                return False
            attempt += 1
            win.setProperty("PlexKM.PendingSubtitle.InternalAttempt", str(attempt))

            subs = []
            try:
                res = self._jsonrpc("Player.GetProperties", {"playerid": 1, "properties": ["subtitles", "currentsubtitle"]})
                subs = (((res or {}).get("result") or {}).get("subtitles") or [])
            except Exception:
                subs = []
            if not subs:
                try:
                    raw = xbmc.Player().getAvailableSubtitleStreams()
                    for i, st in enumerate(list(raw or [])):
                        if isinstance(st, dict):
                            d = dict(st)
                            d.setdefault("index", i)
                            subs.append(d)
                        else:
                            subs.append({"language": str(st or ""), "index": i})
                except Exception:
                    subs = []

            for i, st in enumerate(list(subs or [])):
                if not self._is_korean_subtitle_entry(st):
                    continue
                try:
                    idx = int(st.get("index", i)) if isinstance(st, dict) else i
                except Exception:
                    idx = i
                label = self._internal_subtitle_label(st, idx)
                try:
                    self.setSubtitleStream(idx)
                    try:
                        self.showSubtitles(True)
                    except Exception:
                        pass
                    win.setProperty("PlexKM.PendingSubtitle.InternalDone", "1")
                    xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_INTERNAL_APPLY rating_key=%s index=%s label=%s attempt=%s reason=%s" % (ADDON_ID, self.rating_key, idx, label, attempt, reason), xbmc.LOGINFO)
                    return True
                except Exception as exc:
                    xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_INTERNAL_APPLY_FAILED rating_key=%s index=%s label=%s attempt=%s reason=%s error=%s" % (ADDON_ID, self.rating_key, idx, label, attempt, reason, exc), xbmc.LOGWARNING)
                    return False

            xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_INTERNAL_NONE rating_key=%s attempt=%s streams=%d reason=%s" % (ADDON_ID, self.rating_key, attempt, len(subs or []), reason), xbmc.LOGINFO)
            return False
        except Exception as exc:
            try:
                xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_INTERNAL_GUARD_FAILED reason=%s error=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
            except Exception:
                pass
            return False

    def _apply_pending_default_subtitle(self, reason="tick"):
        """Default subtitle policy after playback starts.

        Priority is Plex/external Korean first.  If no external subtitle is
        pending, fall back to Kodi's internal Korean subtitle stream.
        """
        try:
            if self._shutting_down or _service_stopping(self.monitor):
                return
            win = self._window()
            url = win.getProperty("PlexKM.PendingSubtitle.Url") or ""
            if not url:
                self._apply_internal_korean_default_subtitle(reason=reason)
                return
            rk = win.getProperty("PlexKM.PendingSubtitle.RatingKey") or ""
            if self.rating_key and rk and str(rk) != str(self.rating_key):
                return
            if not self.isPlayingVideo():
                return
            attempt = int(win.getProperty("PlexKM.PendingSubtitle.Attempt") or "0")
            if attempt >= 2:
                return
            label = win.getProperty("PlexKM.PendingSubtitle.Label") or "한국어 (외부)"
            try:
                self.setSubtitles(url)
                try:
                    self.showSubtitles(True)
                except Exception:
                    pass
                try:
                    win.setProperty("PlexKM.CurrentSubtitle.Source", "external")
                    win.setProperty("PlexKM.CurrentSubtitle.Url", url)
                    win.setProperty("PlexKM.CurrentSubtitle.Label", label or "")
                except Exception:
                    pass
                attempt += 1
                win.setProperty("PlexKM.PendingSubtitle.Attempt", str(attempt))
                if attempt >= 2:
                    win.setProperty("PlexKM.PendingSubtitle.Done", "1")
                    win.clearProperty("PlexKM.PendingSubtitle.Url")
                xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_APPLY rating_key=%s attempt=%s label=%s url=1 source=external reason=%s" % (ADDON_ID, rk or self.rating_key, attempt, label, reason), xbmc.LOGINFO)
            except Exception as exc:
                attempt += 1
                win.setProperty("PlexKM.PendingSubtitle.Attempt", str(attempt))
                xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_APPLY_FAILED rating_key=%s attempt=%s label=%s reason=%s error=%s" % (ADDON_ID, rk or self.rating_key, attempt, label, reason, exc), xbmc.LOGWARNING)
        except Exception as exc:
            try:
                xbmc.log("[%s] PLAYBACK_SUBTITLE_DEFAULT_GUARD_FAILED reason=%s error=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    def _start_tracking(self, reason="started"):
        if self._shutting_down or _service_stopping(self.monitor):
            return
        rating_key = self._read_pending_rating_key()
        if not rating_key:
            return
        rating_key = str(rating_key)
        expected_ms = self._read_pending_expected_resume_ms()
        age_ms = self._pending_nowplaying_age_ms()
        with self._lock:
            pos_ms, duration_ms = self._player_times_ms()
            if self._looks_like_stale_player_position(rating_key, reason, pos_ms, duration_ms, expected_ms, age_ms):
                return
            was_active = bool(self._active and self.rating_key == rating_key)
            self.rating_key = rating_key
            self._active = True
            if not was_active:
                self._last_push_ms = 0
        try:
            self._apply_pending_default_subtitle(reason=reason)
        except Exception:
            pass
        if int(duration_ms or 0) <= 0:
            xbmc.log("[%s] PLAYSTATE_TRACK_START_DEFER reason=%s rating_key=%s pos=%s duration=%s expected=%s age_ms=%s" % (ADDON_ID, reason, self.rating_key, pos_ms, duration_ms, expected_ms, age_ms), xbmc.LOGINFO)
            return
        if was_active and reason != "onAVStarted":
            xbmc.log("[%s] PLAYSTATE_TRACK_START_SKIP_DUP reason=%s rating_key=%s pos=%s duration=%s" % (ADDON_ID, reason, self.rating_key, pos_ms, duration_ms), xbmc.LOGINFO)
            return
        xbmc.log("[%s] PLAYSTATE_TRACK_START reason=%s rating_key=%s pos=%s duration=%s expected=%s age_ms=%s" % (ADDON_ID, reason, self.rating_key, pos_ms, duration_ms, expected_ms, age_ms), xbmc.LOGINFO)
        self._async_push("playing", pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=False)

    def _stop_tracking(self, state="stopped", ended=False, shutdown=False):
        with self._lock:
            if not self._active and not self.rating_key:
                self._clear_pending_properties()
                return
            pos_ms, duration_ms = self._player_times_ms()
            rating_key = self.rating_key
            self._active = False
        try:
            if not ended and not shutdown and int(pos_ms or 0) <= 0 and int(duration_ms or 0) <= 0 and self._pending_nowplaying_age_ms() <= 15000:
                xbmc.log("[%s] PLAYSTATE_TRACK_STOP_IGNORED reason=zero_duration_opening rating_key=%s age_ms=%s" % (ADDON_ID, rating_key, self._pending_nowplaying_age_ms()), xbmc.LOGINFO)
                with self._lock:
                    self._active = False
                return
        except Exception:
            pass
        mark_watched = bool(ended or self._is_near_end(pos_ms, duration_ms))
        try:
            pct = (float(pos_ms) / float(duration_ms) * 100.0) if duration_ms else 0.0
        except Exception:
            pct = 0.0
        xbmc.log("[%s] PLAYSTATE_TRACK_STOP state=%s rating_key=%s pos=%s duration=%s pct=%.2f mark_watched=%s" % (ADDON_ID, state, rating_key, pos_ms, duration_ms, pct, "1" if mark_watched else "0"), xbmc.LOGINFO)
        if not shutdown:
            try:
                win = xbmcgui.Window(10000)
                win.setProperty("PlexKM.PlayStateUpdatePending", "1")
                win.setProperty("PlexKM.PlayStatePendingRatingKey", str(rating_key or ""))
                win.setProperty("PlexKM.PlayStatePendingStartedAt", str(int(time.time() * 1000)))
            except Exception:
                pass
        self._async_push(state, pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=(not shutdown), mark_watched=mark_watched, shutdown=shutdown)
        self._clear_pending_properties()
        self.rating_key = ""

    def shutdown_fast(self):
        # v531: Kodi gives service.py only a small shutdown window. Do not start
        # new Plex timeline/scrobble/read-back requests here. Clear local state and
        # let run() return immediately.
        try:
            self._shutting_down = True
            with self._lock:
                self._active = False
                self.rating_key = ""
            self._clear_pending_properties()
            xbmc.log("[%s] PLAYSTATE_SHUTDOWN_FAST_CLEAR" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass

    def tick(self):
        if self.monitor.abortRequested() or self._shutting_down or _service_stopping(self.monitor):
            return
        try:
            playing = self.isPlayingVideo()
        except Exception:
            playing = False
        if playing and not self._active:
            if self._resolver_pre_avstarted_v1547():
                try:
                    win = self._window()
                    if win.getProperty("PlexKM.Playback.ResolverTickHoldLoggedV1547") != "1":
                        win.setProperty("PlexKM.Playback.ResolverTickHoldLoggedV1547", "1")
                        xbmc.log("[%s] PLAYBACK_RESOLVER_TICK_TRACKING_HELD_V1547 action=wait_for_onAVStarted cached_position_untouched=1" % ADDON_ID, xbmc.LOGINFO)
                except Exception:
                    pass
                return
            self._start_tracking(reason="tick_detected")
            return
        if not playing and self._active:
            self._stop_tracking(state="stopped")
            return
        if not playing or not self._active:
            return

        try:
            self._apply_pending_default_subtitle(reason="tick")
        except Exception:
            pass

        now_ms = int(time.time() * 1000)
        if now_ms - self._last_push_ms < 10000:
            return
        self._last_push_ms = now_ms
        pos_ms, duration_ms = self._player_times_ms()
        self._async_push("playing", pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=False)

    def _cancel_auto_preread_v1449(self, reason=""):
        try:
            if pkm_seek_quick and hasattr(pkm_seek_quick, "cancel_manual_preread"):
                pkm_seek_quick.cancel_manual_preread(reason=reason)
            xbmc.log("[%s] PKM_AUTO_PREREAD_CANCEL_V1452 reason=%s" % (ADDON_ID, reason), xbmc.LOGINFO)
        except Exception as exc:
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_CANCEL_FAILED_V1452 reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    def _return_fade_suppresses_preread_v1499(self, reason=""):
        """Return True while Back/return fade is stopping playback.

        v1499: the fade routine intentionally pauses the video for a frozen
        frame.  That synthetic Pause must not start the normal pause pre-read
        workers; otherwise repeated seeks + Back can leave Range readers racing
        against PlayerControl(Stop).
        """
        try:
            win = xbmcgui.Window(10000)
            if win.getProperty("PlexKM.Playback.ReturnFade.Stopping") == "1":
                return True
            if win.getProperty("PlexKM.Playback.ReturnFade.SuppressPreread") == "1":
                return True
            if win.getProperty("PlexKM.Playback.BackStopRequested") == "1":
                return True
        except Exception:
            pass
        return False

    def _start_auto_preread_v1449(self, reason="", force_restart=False):
        if self._shutting_down or _service_stopping(self.monitor):
            return
        if not pkm_seek_quick:
            return
        if self._resume_seek_pending_unverified_v1551():
            try:
                self._cancel_auto_preread_v1449(reason="resume_unverified_v1551_%s" % (reason or "playback"))
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_BLOCKED_RESUME_UNVERIFIED_V1551 reason=%s expected=%s action=no_http_range_competition" % (ADDON_ID, reason or "", self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
            except Exception:
                pass
            return
        if self._return_fade_suppresses_preread_v1499(reason=reason):
            try:
                self._cancel_auto_preread_v1449(reason="ReturnFadeStoppedSuppressStartV1499_%s" % (reason or ""))
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1499 reason=%s state=return_fade_stopping" % (ADDON_ID, reason), xbmc.LOGINFO)
            except Exception:
                pass
            return
        try:
            if not self.isPlayingVideo():
                return
        except Exception:
            return
        # v1635: auxiliary HTTP Range reading is pause-only.  During active
        # playback Kodi/VideoPlayer is the sole owner of the media connection.
        # This is a lifecycle invariant, not a timer or bitrate workaround:
        # no onAVStarted/resume/playing seek path may compete with Kodi for the
        # same Plex/rclone file.
        try:
            paused_policy_v1635 = bool(xbmc.getCondVisibility("Player.Paused"))
        except Exception:
            paused_policy_v1635 = False
        if not paused_policy_v1635:
            try:
                self._cancel_auto_preread_v1449(reason="v1635_pause_only_%s" % (reason or "playing"))
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=%s state=playing policy=pause_only_single_http_reader" % (ADDON_ID, reason or ""), xbmc.LOGINFO)
            except Exception:
                pass
            return
        try:
            now_ms = int(time.time() * 1000)
            # Avoid duplicate bursts while the same position is settling, except seek/pause restarts.
            if (not force_restart) and now_ms - int(self._pause_preread_started_ms or 0) < 900:
                return
            self._pause_preread_started_ms = now_ms
        except Exception:
            pass
        try:
            # v1452: the visual response must be immediate. Show a visible
            # pale-yellow lead before Plex/rclone returns the first Range byte.
            if force_restart:
                try:
                    pkm_seek_quick.cancel_manual_preread(reason="force_restart_%s" % (reason or ""))
                except Exception:
                    pass
            if hasattr(pkm_seek_quick, "prime_preread_visible_marker"):
                pkm_seek_quick.prime_preread_visible_marker(reason="auto_%s" % (reason or "playback"), extra_nib=1)
        except Exception:
            pass

        def _worker():
            try:
                # Give Kodi a short moment to settle Player.Paused and the current time after pause/seek.
                if self.monitor.waitForAbort(0.06):
                    return
                if _service_stopping(self.monitor) or self._shutting_down:
                    return
                if self._return_fade_suppresses_preread_v1499(reason=reason):
                    try:
                        self._cancel_auto_preread_v1449(reason="ReturnFadeStoppedSuppressWorkerV1499_%s" % (reason or ""))
                    except Exception:
                        pass
                    try:
                        xbmc.log("[%s] PKM_AUTO_PREREAD_WORKER_SKIP_V1499 reason=%s state=return_fade_stopping" % (ADDON_ID, reason), xbmc.LOGINFO)
                    except Exception:
                        pass
                    return
                try:
                    if not self.isPlayingVideo():
                        xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1452 reason=%s state=not_playing" % (ADDON_ID, reason), xbmc.LOGINFO)
                        return
                except Exception:
                    return
                try:
                    paused_now = bool(xbmc.getCondVisibility("Player.Paused"))
                except Exception:
                    paused_now = False
                if not paused_now:
                    try:
                        self._cancel_auto_preread_v1449(reason="v1635_worker_resume_%s" % (reason or "playing"))
                    except Exception:
                        pass
                    xbmc.log("[%s] PKM_AUTO_PREREAD_WORKER_SKIP_V1635 reason=%s state=playing policy=pause_only_single_http_reader" % (ADDON_ID, reason or ""), xbmc.LOGINFO)
                    return
                workers = 3
                xbmc.log("[%s] PKM_AUTO_PREREAD_START_V1635 reason=%s mode=pause_only_linear_to_eof paused=1 force_restart=%s workers=%s single_http_reader_during_playback=1" % (ADDON_ID, reason, "1" if force_restart else "0", workers), xbmc.LOGINFO)
                pkm_seek_quick.manual_preread({
                    "source": "continuous_preread_%s" % (reason or "playback"),
                    "pause": "0",
                    "resume": "0",
                    "auto_resume": "0",
                    "ahead": "0",
                    "to_end": "1",
                    "force_restart": "1" if force_restart else "0",
                    "workers": str(workers),
                })
            except Exception as exc:
                try:
                    xbmc.log("[%s] PKM_AUTO_PREREAD_FAILED_V1452 reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
                except Exception:
                    pass

        try:
            t = threading.Thread(target=_worker, name="PlexKMAutoLinearPreReadV1452")
            t.daemon = True
            self._pause_preread_thread = t
            t.start()
        except Exception:
            pass

    def _reset_preread_cache_for_new_playback_v1484(self, reason=""):
        try:
            if pkm_seek_quick and hasattr(pkm_seek_quick, "reset_preread_cache_for_new_playback"):
                pkm_seek_quick.reset_preread_cache_for_new_playback(reason=reason)
                xbmc.log("[%s] PKM_AUTO_PREREAD_NEW_PLAYBACK_RESET_V1484 reason=%s" % (ADDON_ID, reason), xbmc.LOGINFO)
        except Exception as exc:
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_NEW_PLAYBACK_RESET_FAILED_V1484 reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    def onAVStarted(self):
        try:
            win = xbmcgui.Window(10000)
            _resolver_token = win.getProperty("PlexKM.Playback.ResolverTokenV1547") or ""
            if _resolver_token:
                win.setProperty("PlexKM.Playback.ResolverPhaseV1547", "avstarted")
                win.setProperty("PlexKM.Playback.ResolverAVStartedAtMsV1547", str(int(time.time() * 1000)))
                xbmc.log("[%s] PLAYBACK_REAL_SESSION_BEGIN_V1547 event=onAVStarted token=%s cached_position_untouched=1" % (ADDON_ID, _resolver_token), xbmc.LOGINFO)
            win.clearProperty("PlexKM.Playback.OpeningActive")
            win.clearProperty("PlexKM.Playback.OpeningRatingKey")
            xbmc.log("[%s] PLAYBACK_OPENING_ACTIVE_CLEAR_V1450 reason=onAVStarted" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass
        self._clear_native_opening_spinner_v1415(reason="onAVStarted")
        self._start_tracking(reason="onAVStarted")
        self._reset_preread_cache_for_new_playback_v1484(reason="onAVStarted")
        self._cancel_auto_preread_v1449(reason="onAVStarted_v1635_playback_owns_network")
        try:
            xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=onAVStarted state=playing policy=pause_only_single_http_reader" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass
        try:
            from resources.lib import pkm_video_select
            pkm_video_select.apply_saved_video_defaults(reason="onAVStarted", delayed=True)
        except Exception:
            try:
                xbmc.log("[%s] video_default_apply_failed\n%s" % (ADDON_ID, traceback.format_exc()), xbmc.LOGWARNING)
            except Exception:
                pass

    def onPlayBackStarted(self):
        # v1547: PlayMedia(plugin://...) first creates a short resolver player.
        # Do not create the real Plex tracking session from that placeholder.
        # The movie session is owned exclusively by onAVStarted.
        if self._resolver_pre_avstarted_v1547():
            try:
                win = self._window()
                win.setProperty("PlexKM.Playback.ResolverPhaseV1547", "resolver_started")
                xbmc.log("[%s] PLAYBACK_RESOLVER_PLACEHOLDER_START_BLOCKED_V1547 action=no_tracking_no_preread wait_for=onAVStarted token=%s" % (ADDON_ID, win.getProperty("PlexKM.Playback.ResolverTokenV1547") or ""), xbmc.LOGINFO)
            except Exception:
                pass
            return
        # v1420: non-resolver/direct playback keeps the legacy behavior.
        try:
            xbmc.log("[%s] PLAYBACK_NATIVE_OPENING_SPINNER_KEEP_PENDING_V1420 reason=onPlayBackStarted" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass
        self._start_tracking(reason="onPlayBackStarted")
        self._reset_preread_cache_for_new_playback_v1484(reason="onPlayBackStarted")
        self._cancel_auto_preread_v1449(reason="onPlayBackStarted_v1635_playback_owns_network")
        try:
            xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=onPlayBackStarted state=playing policy=pause_only_single_http_reader" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass

    def onPlayBackPaused(self):
        if self._shutting_down or _service_stopping(self.monitor):
            return
        if self._resume_seek_pending_unverified_v1551():
            try:
                self._cancel_auto_preread_v1449(reason="resume_unverified_pause_v1551")
                xbmc.log("[%s] PLAYSTATE_PAUSE_TIMELINE_HELD_V1551 reason=native_resume_position_not_verified expected=%s" % (ADDON_ID, self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
            except Exception:
                pass
            return
        if self._return_fade_suppresses_preread_v1499(reason="onPlayBackPaused"):
            try:
                self._cancel_auto_preread_v1449(reason="ReturnFadeStoppedOnPlayBackPausedV1499")
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_PAUSE_SKIP_V1499 reason=return_fade_stop" % ADDON_ID, xbmc.LOGINFO)
            except Exception:
                pass
            return
        pos_ms, duration_ms = self._player_times_ms()
        self._async_push("paused", pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=False)
        # v1452: Pause restarts from the exact paused
        # position with pause workers=3 and prime the OSD immediately so the pale-yellow
        # cache lead appears without waiting for the first HTTP Range byte.
        self._start_auto_preread_v1449(reason="onPlayBackPaused", force_restart=True)

    def onPlayBackResumed(self):
        if self._shutting_down or _service_stopping(self.monitor):
            return
        if self._resume_seek_pending_unverified_v1551():
            try:
                self._cancel_auto_preread_v1449(reason="resume_unverified_resume_v1551")
                xbmc.log("[%s] PLAYSTATE_RESUME_TIMELINE_HELD_V1551 reason=native_resume_position_not_verified expected=%s" % (ADDON_ID, self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
            except Exception:
                pass
            return
        if self._return_fade_suppresses_preread_v1499(reason="onPlayBackResumed"):
            try:
                self._cancel_auto_preread_v1449(reason="ReturnFadeStoppedOnPlayBackResumedV1499")
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_RESUME_SKIP_V1499 reason=return_fade_stop" % ADDON_ID, xbmc.LOGINFO)
            except Exception:
                pass
            return
        # v1635: resuming hands exclusive media-network ownership back to Kodi.
        self._cancel_auto_preread_v1449(reason="onPlayBackResumed_v1635_playback_owns_network")
        try:
            xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=onPlayBackResumed state=playing policy=pause_only_single_http_reader" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass
        pos_ms, duration_ms = self._player_times_ms()
        self._async_push("playing", pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=False)

    def onPlayBackSeek(self, time_value, seek_offset):
        if self._shutting_down or _service_stopping(self.monitor):
            return
        if self._return_fade_suppresses_preread_v1499(reason="onPlayBackSeek"):
            try:
                self._cancel_auto_preread_v1449(reason="ReturnFadeStoppedOnPlayBackSeekV1499")
            except Exception:
                pass
            try:
                xbmc.log("[%s] PKM_AUTO_PREREAD_SEEK_SKIP_V1499 reason=return_fade_stop" % ADDON_ID, xbmc.LOGINFO)
            except Exception:
                pass
            return
        pos_ms, duration_ms = self._player_times_ms()
        if self._resume_seek_pending_unverified_v1551():
            try:
                self._cancel_auto_preread_v1449(reason="resume_seek_callback_unverified_v1551")
                xbmc.log("[%s] PKM_AUTO_PREREAD_SEEK_CALLBACK_BLOCKED_V1551 pos=%s duration=%s expected=%s action=wait_for_actual_position" % (ADDON_ID, pos_ms, duration_ms, self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
            except Exception:
                pass
        else:
            try:
                self._cancel_auto_preread_v1449(reason="onPlayBackSeek_restart")
                if xbmc.getCondVisibility("Player.Paused"):
                    self._start_auto_preread_v1449(reason="onPlayBackSeekPaused", force_restart=True)
                else:
                    xbmc.log("[%s] PKM_AUTO_PREREAD_SKIP_V1635 reason=onPlayBackSeek state=playing policy=pause_only_single_http_reader" % ADDON_ID, xbmc.LOGINFO)
            except Exception:
                pass
        if not self._active:
            try:
                xbmc.log("[%s] PLAYSTATE_SEEK_TIMELINE_HELD_V1548 reason=tracking_not_verified pos=%s duration=%s expected=%s" % (ADDON_ID, pos_ms, duration_ms, self._read_pending_expected_resume_ms()), xbmc.LOGINFO)
            except Exception:
                pass
            return
        self._async_push("playing", pos_ms=pos_ms, duration_ms=duration_ms, refresh_after=False)

    def _mark_post_playback_ui_session_v1635(self, reason=""):
        """Switch Home sidebar transitions to stale-while-compose after real playback.

        A completed playback return must never be reclassified as a cold visual
        start.  Keep the current scene visible and atomically publish the target
        section when ready; no section spinner is permitted for the remainder of
        this Kodi process.  Window(10000) naturally resets on a real Kodi restart.
        """
        try:
            win = xbmcgui.Window(10000)
            win.setProperty("PlexKM.Home.PostPlaybackSectionNoSpinnerV1635", "1")
            win.setProperty("PlexKM.Home.PostPlaybackSectionNoSpinnerAtV1635", str(int(time.time() * 1000)))
            for prop in (
                "PlexKM.Section.FirstVisitGateV1620",
                "PlexKM.Section.FirstVisitGateKeyV1620",
                "PlexKM.Section.FirstVisitGateTokenV1620",
            ):
                win.clearProperty(prop)
            xbmc.log("[%s] POST_PLAYBACK_SECTION_POLICY_V1635 reason=%s mode=keep_previous_scene_atomic_commit spinner=0 session_lifetime=1" % (ADDON_ID, reason or ""), xbmc.LOGINFO)
        except Exception:
            pass

    def onPlayBackStopped(self):
        # v1547: the plugin resolver emits its own pre-AV stop callback.  Block
        # that callback at the lifecycle boundary so it never reaches the real
        # session tracker, never clears NowPlaying, and never cancels opening.
        if self._resolver_pre_avstarted_v1547():
            try:
                win = self._window()
                win.setProperty("PlexKM.Playback.ResolverPhaseV1547", "handoff_stop_blocked")
                win.setProperty("PlexKM.Playback.ResolverHandoffStopAtMsV1547", str(int(time.time() * 1000)))
                xbmc.log("[%s] PLAYBACK_RESOLVER_BOUNDARY_STOP_BLOCKED_V1547 action=not_entered_real_session tracking_untouched=1 opening_kept=1 resume_untouched=1 token=%s" % (ADDON_ID, win.getProperty("PlexKM.Playback.ResolverTokenV1547") or ""), xbmc.LOGINFO)
            except Exception:
                pass
            return
        try:
            xbmcgui.Window(10000).clearProperty("PlexKM.Playback.OpeningActive")
            xbmcgui.Window(10000).clearProperty("PlexKM.Playback.OpeningRatingKey")
        except Exception:
            pass
        self._cancel_auto_preread_v1449(reason="onPlayBackStopped")
        self._mark_post_playback_ui_session_v1635(reason="onPlayBackStopped")
        self._clear_native_opening_spinner_v1415(reason="onPlayBackStopped")
        if self._shutting_down or _service_stopping(self.monitor):
            self.shutdown_fast()
        else:
            self._stop_tracking(state="stopped")
        self._clear_resolver_phase_v1547(reason="real_onPlayBackStopped")

    def onPlayBackEnded(self):
        try:
            xbmcgui.Window(10000).clearProperty("PlexKM.Playback.OpeningActive")
            xbmcgui.Window(10000).clearProperty("PlexKM.Playback.OpeningRatingKey")
        except Exception:
            pass
        self._cancel_auto_preread_v1449(reason="onPlayBackEnded")
        self._mark_post_playback_ui_session_v1635(reason="onPlayBackEnded")
        self._clear_native_opening_spinner_v1415(reason="onPlayBackEnded")
        if self._shutting_down or _service_stopping(self.monitor):
            self.shutdown_fast()
        else:
            self._stop_tracking(state="stopped", ended=True)
        self._clear_resolver_phase_v1547(reason="onPlayBackEnded")


def _autostart_home_window(monitor):
    """Open Plex KM Home automatically without exposing Kodi Home.

    v984: Startup.xml is visual-only. The service is the single owner of PKM
    Home autostart, so skin startup cannot accidentally run the root plugin path
    or show the interactive initial-sync progress dialog.
    """
    def _worker():
        try:
            try:
                _startup_home_v1643 = xbmcgui.Window(10000)
                _startup_home_v1643.setProperty("PlexKM.SkinStartupSplash", "1")
                _startup_home_v1643.setProperty("PlexKM.Startup.ProgressV1845", "3")
                _startup_home_v1643.setProperty("PlexKM.Startup.ProgressReasonV1845", "service_start")
                _startup_home_v1643.setProperty("PlexKM.Startup.DisplayProgressV1891", "3")
                _startup_home_v1643.setProperty("PlexKM.Startup.DisplayReasonV1891", "service_start")
                xbmc.executebuiltin("SetProperty(PlexKM.Startup.ProgressV1845,3,home)")
                xbmc.executebuiltin("SetProperty(PlexKM.Startup.ProgressReasonV1845,service_start,home)")
                xbmc.executebuiltin("SetProperty(PlexKM.Startup.DisplayProgressV1891,3,home)")
                xbmc.executebuiltin("SetProperty(PlexKM.Startup.DisplayReasonV1891,service_start,home)")
                _startup_home_v1643.setProperty("PlexKM.ServiceAutostartV984", "1")
                _startup_home_v1643.clearProperty("PlexKM.Home.StartupReadyV1619")
                _startup_home_v1643.clearProperty("PlexKM.Home.FullSceneComposedV1643")
                _startup_home_v1643.clearProperty("PlexKM.Home.StartupCurrentMenuCompleteV1643")
                _startup_home_v1643.clearProperty("PlexKM.Home.PostStartupBackgroundStartedV1643")
                _startup_home_v1643.clearProperty("PlexKM.Home.PostStartupBackgroundStartedV1645")
                _startup_home_v1643.clearProperty("PlexKM.Home.PostStartupBackgroundModeV1645")
                _startup_home_v1643.clearProperty("PlexKM.Cine21.PostRevealDoneV1645")
                _startup_home_v1643.clearProperty("PlexKM.Cine21.NextStartupApplyV1645")
                _startup_home_v1643.clearProperty("PlexKM.StartupSnapshotSyncDoneV1644")
                _startup_home_v1643.clearProperty("PlexKM.StartupSnapshotSyncSuccessV1644")
                _startup_home_v1643.clearProperty("PlexKM.StartupPlaystateSyncDoneV1644")
                _startup_home_v1643.clearProperty("PlexKM.Home.AllSidebarScenesReadyV1644")
                _startup_home_v1643.setProperty("PlexKM.RuntimeWidgetUpdatesDisabledV1644", "1")
                xbmc.log("[%s] STARTUP_SPLASH_ARM_V1647 source=user_4k pipeline=local_home_first network_post_reveal" % ADDON_ID, xbmc.LOGINFO)
                xbmc.log("[%s] STARTUP_PROGRESS_V1847 value=3 reason=service_start gui_invalidate=1" % ADDON_ID, xbmc.LOGINFO)
            except Exception:
                pass

            # v1841: the splash is already visible before this point, so do not
            # impose an unconditional 400 ms floor on a Home scene that may be
            # ready locally. Try immediately and use short, bounded retries only
            # when Kodi or the addon window is not ready yet.
            delays = (0.0, 0.25, 0.6, 1.2, 2.0, 3.0)
            for attempt, delay_sec in enumerate(delays, start=1):
                # Kodi treats waitForAbort(0) as an unbounded wait on some
                # builds.  The first attempt is intentionally immediate, so do
                # not call waitForAbort at all for the zero-delay slot.
                if float(delay_sec) > 0 and monitor.waitForAbort(float(delay_sec)):
                    return
                if _service_stopping(monitor):
                    return
                xbmc.log("[%s] AUTOSTART_HOME_ATTEMPT_V1842 attempt=%d delay=%.2f" % (
                    ADDON_ID, attempt, float(delay_sec)
                ), xbmc.LOGINFO)

                config_ready = _plex_config_ready()
                try:
                    home = xbmcgui.Window(10000)
                    if config_ready:
                        home.clearProperty("PlexKM.Home.SettingsRequired")
                        home.clearProperty("PlexKM.StartupSettingsIncomplete")
                    else:
                        home.setProperty("PlexKM.Home.SettingsRequired", "1")
                        home.setProperty("PlexKM.StartupSettingsIncomplete", "1")
                        xbmc.log("[%s] AUTOSTART_HOME_EMPTY reason=settings_incomplete_v1270 attempt=%d" % (ADDON_ID, attempt), xbmc.LOGINFO)
                except Exception:
                    pass

                if _settings_dialog_active():
                    xbmc.log("[%s] AUTOSTART_HOME_WAIT_V1916 reason=modal_active attempt=%d" % (ADDON_ID, attempt), xbmc.LOGINFO)
                    while _settings_dialog_active():
                        if monitor.waitForAbort(0.25) or _service_stopping(monitor):
                            return
                    xbmc.log("[%s] AUTOSTART_HOME_RESUME_V1916 reason=modal_closed attempt=%d" % (ADDON_ID, attempt), xbmc.LOGINFO)

                try:
                    home = xbmcgui.Window(10000)
                    if home.getProperty("PlexKM.HomeWindowOpening") == "true" or home.getProperty("PlexKM.HomeWindowActive") == "true":
                        xbmc.log("[%s] AUTOSTART_HOME_SKIP reason=already_open attempt=%d" % (ADDON_ID, attempt), xbmc.LOGINFO)
                        return
                    home.setProperty("PlexKM.SkinStartupSplash", "1")
                except Exception:
                    pass

                try:
                    if xbmc.Player().isPlayingVideo():
                        xbmc.log("[%s] AUTOSTART_HOME_SKIP reason=player_active attempt=%d" % (ADDON_ID, attempt), xbmc.LOGINFO)
                        return
                except Exception:
                    pass

                try:
                    core = _load_core()
                    home = xbmcgui.Window(10000)
                    # v1647: startup reveal is local-only.  Network synchronization
                    # must never own the splash lifetime.  The previous v1644 path
                    # waited for onDeck, all selected sections and metadata repair
                    # before Home could even open, making a 3 second startup
                    # structurally impossible.
                    home.setProperty("PlexKM.StartupPlaystateSyncDoneV1644", "1")
                    home.setProperty("PlexKM.StartupSnapshotSyncDoneV1644", "1")
                    home.setProperty("PlexKM.StartupSnapshotSyncSuccessV1644", "1" if config_ready else "0")
                    xbmc.log("[%s] STARTUP_LOCAL_GATE_READY_V1647 attempt=%d network_blocking=0 next_start_apply=1" % (ADDON_ID, attempt), xbmc.LOGINFO)
                    if config_ready:
                        def _post_reveal_sync_v1647():
                            try:
                                wait_started_v1647 = time.time()
                                while not monitor.abortRequested():
                                    if xbmcgui.Window(10000).getProperty("PlexKM.Home.StartupReadyV1619") == "1":
                                        break
                                    if (time.time() - wait_started_v1647) >= 30.0:
                                        xbmc.log("[%s] POST_REVEAL_PLEX_SYNC_SKIP_V1647 reason=home_not_revealed" % ADDON_ID, xbmc.LOGWARNING)
                                        return
                                    if monitor.waitForAbort(0.10):
                                        return
                                # v1649: allow the dynamic local sidebar queue to
                                # finish before DB-heavy Plex synchronization.  The
                                # queue size comes from the actual configured sidebar,
                                # not a fixed section count.  This never owns the
                                # startup splash and is bounded for damaged libraries.
                                prewarm_wait_v1649 = time.time()
                                while not monitor.abortRequested():
                                    win_v1649 = xbmcgui.Window(10000)
                                    if (win_v1649.getProperty("PlexKM.Home.AllSectionPrewarmDoneV1649") == "1" or
                                            win_v1649.getProperty("PlexKM.Home.AllSectionPrewarmFinishedV1649") == "1"):
                                        break
                                    if time.time() - prewarm_wait_v1649 >= 30.0:
                                        break
                                    if monitor.waitForAbort(0.08):
                                        return
                                xbmc.log("[%s] POST_REVEAL_PLEX_SYNC_BEGIN_V1649 apply=next_kodi_start dynamic_sidebar_prewarm_priority=1 count=%s completed=%s failed=%s" % (
                                    ADDON_ID,
                                    xbmcgui.Window(10000).getProperty("PlexKM.Home.AllSectionPrewarmCountV1649") or "0",
                                    xbmcgui.Window(10000).getProperty("PlexKM.Home.AllSectionPrewarmCompletedV1649") or "0",
                                    xbmcgui.Window(10000).getProperty("PlexKM.Home.AllSectionPrewarmFailedV1649") or "0"
                                ), xbmc.LOGINFO)
                                try:
                                    core.sync_play_state_from_plex_light(reason="post_reveal_v1647_next_start")
                                except Exception as playstate_exc_v1647:
                                    xbmc.log("[%s] POST_REVEAL_PLAYSTATE_SYNC_FAILED_V1647 error=%s" % (ADDON_ID, playstate_exc_v1647), xbmc.LOGWARNING)
                                ok_v1647 = bool(core.ensure_startup_cache_ready(
                                    show_progress=False, notice_progress=True, caller="service_startup"
                                ))
                                xbmc.log("[%s] POST_REVEAL_PLEX_SYNC_DONE_V1649 success=%d apply=next_kodi_start" % (ADDON_ID, 1 if ok_v1647 else 0), xbmc.LOGINFO)
                            except Exception as sync_exc_v1647:
                                xbmc.log("[%s] POST_REVEAL_PLEX_SYNC_FAILED_V1649 error=%s" % (ADDON_ID, sync_exc_v1647), xbmc.LOGWARNING)
                        t_sync_v1647 = threading.Thread(target=_post_reveal_sync_v1647, name="PlexKMPostRevealSyncV1647")
                        t_sync_v1647.daemon = True
                        t_sync_v1647.start()

                    home.setProperty("PlexKM.Startup.ProgressV1845", "8")
                    home.setProperty("PlexKM.Startup.ProgressReasonV1845", "local_gate_ready")
                    home.setProperty("PlexKM.Startup.DisplayProgressV1891", "8")
                    home.setProperty("PlexKM.Startup.DisplayReasonV1891", "local_gate_ready")
                    xbmc.executebuiltin("SetProperty(PlexKM.Startup.ProgressV1845,8,home)")
                    xbmc.executebuiltin("SetProperty(PlexKM.Startup.ProgressReasonV1845,local_gate_ready,home)")
                    xbmc.executebuiltin("SetProperty(PlexKM.Startup.DisplayProgressV1891,8,home)")
                    xbmc.executebuiltin("SetProperty(PlexKM.Startup.DisplayReasonV1891,local_gate_ready,home)")
                    xbmc.log("[%s] STARTUP_PROGRESS_V1847 value=8 reason=local_gate_ready gui_invalidate=1" % ADDON_ID, xbmc.LOGINFO)
                    xbmc.log("[%s] AUTOSTART_HOME_OPEN_V1647 action=open_window_home attempt=%d source=local_db" % (ADDON_ID, attempt), xbmc.LOGINFO)
                    core.open_window_home({"index": "home", "sort": "added", "autostart": "1", "source": "service_startup_v1647_local", "attempt": str(attempt), "no_interactive_sync": "1"})
                    return
                except Exception as exc:
                    xbmc.log("[%s] AUTOSTART_HOME_ATTEMPT_FAILED_V984 attempt=%d error=%s" % (ADDON_ID, attempt, exc), xbmc.LOGWARNING)

            xbmc.log("[%s] AUTOSTART_HOME_FAILED retries_exhausted_v984" % ADDON_ID, xbmc.LOGERROR)
        except Exception as exc:
            xbmc.log("[%s] AUTOSTART_HOME_FAILED_V984: %s" % (ADDON_ID, exc), xbmc.LOGERROR)

    t = threading.Thread(target=_worker, name="PlexKMHomeAutostartV984")
    t.daemon = True
    t.start()


def _set_fast_startup_plex_notice(line1="Plex 서버 응답 없음", line2="서버 상태와 네트워크를 확인해주세요", reason="startup_fast_probe"):
    """Set the sticky PKM notice directly through Window(10000) properties.

    This is intentionally independent of Home being fully built.  The properties
    are ready as soon as the skin overlay appears, so Plex-offline state is visible
    while Home continues to open from the local DB.
    """
    try:
        if pkm_notify and hasattr(pkm_notify, "pkm_notice_set"):
            pkm_notify.pkm_notice_set("Plex 연결 실패", line1, line2, sticky=True, force_replace=True)
            try:
                win = xbmcgui.Window(10000)
                win.setProperty("PlexKM.PlexOffline", "1")
                win.setProperty("PlexKM.PlexOfflineReason", str(reason or "offline"))
                win.setProperty("PlexKM.PlexOfflineLine1", str(line1 or "Plex 서버 응답 없음"))
                win.setProperty("PlexKM.PlexOfflineLine2", str(line2 or "서버 상태와 네트워크를 확인해주세요"))
                win.setProperty("PlexKM.PlexOfflineAt", str(int(time.time())))
            except Exception:
                pass
            xbmc.log("[%s] FAST_PLEX_OFFLINE_NOTICE_SET reason=%s path=pkm_notify line1=%s" % (ADDON_ID, reason, line1), xbmc.LOGWARNING)
            return True
    except Exception as exc:
        try:
            xbmc.log("[%s] FAST_PLEX_OFFLINE_NOTICE_SET_FAILED reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
        except Exception:
            pass
    try:
        win = xbmcgui.Window(10000)
        token = str(int(time.time() * 1000))
        win.setProperty("PlexKM.Notify.Title", "Plex 연결 실패")
        win.setProperty("PlexKM.Notify.Line1", str(line1 or "Plex 서버 응답 없음"))
        win.setProperty("PlexKM.Notify.Line2", str(line2 or "서버 상태와 네트워크를 확인해주세요"))
        win.setProperty("PlexKM.Notify.Token", token)
        win.setProperty("PlexKM.Notify.Sticky", "1")
        win.setProperty("PlexKM.Notify.Active", "1")
        win.setProperty("PlexKM.PlexOffline", "1")
        win.setProperty("PlexKM.PlexOfflineReason", str(reason or "offline"))
        win.setProperty("PlexKM.PlexOfflineLine1", str(line1 or "Plex 서버 응답 없음"))
        win.setProperty("PlexKM.PlexOfflineLine2", str(line2 or "서버 상태와 네트워크를 확인해주세요"))
        win.setProperty("PlexKM.PlexOfflineAt", str(int(time.time())))
        xbmc.log("[%s] FAST_PLEX_OFFLINE_NOTICE_SET reason=%s path=window_props line1=%s" % (ADDON_ID, reason, line1), xbmc.LOGWARNING)
        return True
    except Exception:
        return False


def _clear_fast_startup_plex_notice(reason="startup_probe_ok"):
    """Clear only the offline failure notice after the fast /identity probe.

    v1311: this quick health probe must not clear normal status/progress
    notices such as Plex connection check or PKM update progress.  v1310 used
    a force clear and removed the only visible notice while initial library
    sync was still running.
    """
    cleared = False
    try:
        if pkm_notify and hasattr(pkm_notify, "pkm_notice_clear_if_title"):
            cleared = bool(pkm_notify.pkm_notice_clear_if_title(["Plex 연결 실패"], force=True))
    except Exception:
        pass
    try:
        win = xbmcgui.Window(10000)
        if win.getProperty("PlexKM.Notify.Title") == "Plex 연결 실패":
            for key in ("PlexKM.Notify.Active", "PlexKM.Notify.Title", "PlexKM.Notify.Line1", "PlexKM.Notify.Line2", "PlexKM.Notify.Token", "PlexKM.Notify.Sticky"):
                win.clearProperty(key)
            cleared = True
        for key in ("PlexKM.PlexOffline", "PlexKM.PlexOfflineReason", "PlexKM.PlexOfflineLine1", "PlexKM.PlexOfflineLine2", "PlexKM.PlexOfflineAt"):
            win.clearProperty(key)
    except Exception:
        pass
    xbmc.log("[%s] FAST_PLEX_OFFLINE_NOTICE_CLEAR_V1311 reason=%s cleared=%s" % (ADDON_ID, reason, "1" if cleared else "0"), xbmc.LOGINFO)
    return True


def _startup_fast_plex_probe(core, monitor, timeout_sec=1.15):
    """Probe Plex quickly after Home autostart has been requested.

    v1289: The old service flow blocked on /library/onDeck with an 8s timeout
    before PKM Home could open.  When PMS was stopped the screen looked frozen
    and the first notice could only be logged.  This fast probe runs in a daemon
    worker, uses a short timeout, sets a sticky PKM notice immediately on failure,
    and never blocks Home startup.
    """
    if not core:
        return

    def _worker():
        try:
            if monitor.waitForAbort(0.45) or _service_stopping(monitor):
                return
            if not _plex_config_ready():
                return
            # v1686: during first setup, token authentication and library selection
            # own the Plex connection.  The startup health probe must not run in
            # parallel with the existing manual-token fetch_sections flow.
            try:
                state = core.load_state() if hasattr(core, "load_state") else {}
                if not bool((state or {}).get("selected_sections_configured", False)):
                    xbmc.log("[%s] FAST_PLEX_PROBE_SKIP_V1686 reason=library_selection_not_configured" % ADDON_ID, xbmc.LOGINFO)
                    return
            except Exception:
                pass
            try:
                xbmc.log("[%s] FAST_PLEX_PROBE_BEGIN path=/identity timeout=%.2f" % (ADDON_ID, float(timeout_sec or 1.15)), xbmc.LOGINFO)
                # Use Plex's lightweight identity endpoint.  This is only a health
                # probe, not a content pull, so it must not delay Home building.
                core.plex_request_xml("/identity", timeout=float(timeout_sec or 1.15), log_failures=False)
                _clear_fast_startup_plex_notice(reason="startup_fast_probe_ok")
                xbmc.log("[%s] FAST_PLEX_PROBE_OK path=/identity" % ADDON_ID, xbmc.LOGINFO)
            except Exception as exc:
                _set_fast_startup_plex_notice("Plex 서버 응답 없음", "서버 상태와 네트워크를 확인해주세요", reason="startup_fast_probe_fail")
                xbmc.log("[%s] FAST_PLEX_PROBE_FAIL path=/identity timeout=%.2f err=%s" % (ADDON_ID, float(timeout_sec or 1.15), exc), xbmc.LOGWARNING)
        except Exception as exc:
            try:
                xbmc.log("[%s] FAST_PLEX_PROBE_WORKER_FAILED err=%s" % (ADDON_ID, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    t = threading.Thread(target=_worker, name="PlexKMFastPlexProbeV1289")
    t.daemon = True
    t.start()


def _startup_playstate_light_background(core, monitor):
    """Run the startup Continue Watching/onDeck pull without blocking Home."""
    if not core:
        return

    def _worker():
        try:
            if monitor.waitForAbort(0.1) or _service_stopping(monitor):
                return
            if _plex_offline_active():
                xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_BACKGROUND_SKIP reason=plex_offline_v1290" % ADDON_ID, xbmc.LOGWARNING)
                return
            if _server_switch_pending_active_v1310():
                xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_BACKGROUND_SKIP reason=server_switch_pending_v1310" % ADDON_ID, xbmc.LOGWARNING)
                return
            xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_BACKGROUND_BEGIN" % ADDON_ID, xbmc.LOGINFO)
            core.sync_play_state_from_plex_light(reason="service_startup_background_v1289")
            xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_BACKGROUND_END" % ADDON_ID, xbmc.LOGINFO)
        except Exception as exc:
            try:
                xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_BACKGROUND_FAILED err=%s" % (ADDON_ID, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    t = threading.Thread(target=_worker, name="PlexKMStartupPlayStateLightV1289")
    t.daemon = True
    t.start()




def _player_has_video():
    try:
        if xbmc.Player().isPlayingVideo():
            return True
    except Exception:
        pass
    try:
        return bool(
            xbmc.getCondVisibility("Player.HasVideo")
            or xbmc.getCondVisibility("Window.IsActive(fullscreenvideo)")
            or xbmc.getCondVisibility("Window.IsActive(videoosd)")
        )
    except Exception:
        return False


def _plex_offline_active():
    try:
        return xbmcgui.Window(10000).getProperty("PlexKM.PlexOffline") == "1"
    except Exception:
        return False


def _startup_sync_background(core, monitor):
    """Run the one-time post-Home startup update check with PKM small notice.

    Initial install keeps the existing interactive first-sync path.  Later Kodi
    starts open PKM Home first, then show a small top-right status line while
    changed libraries are checked/refreshed.  No focus/navigation control here.
    """
    def _worker():
        try:
            try:
                if xbmcgui.Window(10000).getProperty("PlexKM.StartupSnapshotSyncDoneV1644") == "1":
                    xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP_V1644 reason=snapshot_already_synced_under_cover" % ADDON_ID, xbmc.LOGINFO)
                    return
            except Exception:
                pass
            if _plex_offline_active():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=plex_offline_v1290" % ADDON_ID, xbmc.LOGWARNING)
                return
            if _server_switch_pending_active_v1310():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=server_switch_pending_v1310" % ADDON_ID, xbmc.LOGWARNING)
                return
            if not _bool_setting("startup_prewarm", True):
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=startup_prewarm_disabled" % ADDON_ID, xbmc.LOGINFO)
                return
            if not getattr(core, "initial_sync_done", lambda: False)():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=initial_sync_not_done" % ADDON_ID, xbmc.LOGINFO)
                return
            # v948: do not start service startup sync while PKM Home is still
            # building its first visible widgets.  The sync is network/DB heavy
            # and was starting before HOME_APPEND_XML_ROWS, making the Home row
            # appear late even though the screen had already opened.
            win_guard = xbmcgui.Window(10000)
            waited_ms = 0
            while waited_ms < 9000:
                if monitor.waitForAbort(0.2):
                    return
                waited_ms += 200
                if _player_has_video():
                    xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=player_active" % ADDON_ID, xbmc.LOGINFO)
                    return
                try:
                    if win_guard.getProperty("PlexKM.Home.InitialWidgetsReady") == "1":
                        break
                except Exception:
                    pass
            try:
                ready_flag = win_guard.getProperty("PlexKM.Home.InitialWidgetsReady") or ""
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_HOME_READY_WAIT waited_ms=%d ready=%s" % (ADDON_ID, waited_ms, ready_flag), xbmc.LOGINFO)
            except Exception:
                ready_flag = ""
            if ready_flag != "1":
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=home_not_ready_no_startup_sync" % ADDON_ID, xbmc.LOGWARNING)
                return
            if _player_has_video():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=player_active" % ADDON_ID, xbmc.LOGINFO)
                return
            if _service_stopping(monitor):
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=service_stopping_before_begin" % ADDON_ID, xbmc.LOGINFO)
                return
            if _service_stopping(monitor):
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=service_stopping_before_core" % ADDON_ID, xbmc.LOGINFO)
                return
            if _plex_offline_active():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=plex_offline_before_begin_v1290" % ADDON_ID, xbmc.LOGWARNING)
                return
            if _server_switch_pending_active_v1310():
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP reason=server_switch_pending_before_begin_v1310" % ADDON_ID, xbmc.LOGWARNING)
                return
            # v1644: the post-Home worker can be created before the under-cover
            # snapshot sync has finished.  Re-check here after the Home-ready wait
            # so it cannot run the same Plex sync a second time.
            try:
                if win_guard.getProperty("PlexKM.StartupSnapshotSyncDoneV1644") == "1":
                    xbmc.log("[%s] STARTUP_SYNC_SERVICE_SKIP_V1644 reason=snapshot_synced_during_home_wait" % ADDON_ID, xbmc.LOGINFO)
                    return
            except Exception:
                pass
            xbmc.log("[%s] STARTUP_SYNC_SERVICE_NOTICE_BEGIN" % ADDON_ID, xbmc.LOGINFO)
            core.ensure_startup_cache_ready(show_progress=False, notice_progress=True, caller="service_startup")
            if _service_stopping(monitor):
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_NOTICE_ABORTED_BY_STOP" % ADDON_ID, xbmc.LOGINFO)
                return
            xbmc.log("[%s] STARTUP_SYNC_SERVICE_NOTICE_END" % ADDON_ID, xbmc.LOGINFO)
        except Exception as exc:
            try:
                xbmc.log("[%s] STARTUP_SYNC_SERVICE_NOTICE_FAILED: %s" % (ADDON_ID, exc), xbmc.LOGWARNING)
            except Exception:
                pass

    t = threading.Thread(target=_worker)
    t.daemon = True
    t.start()






def _poll_incremental_updates(core, monitor, min_interval_sec=120):
    """v1644: runtime Plex/widget snapshot is immutable until next Kodi start."""
    try:
        win_v1644 = xbmcgui.Window(10000)
        if win_v1644.getProperty("PlexKM.RuntimePollSkipLoggedV1644") != "1":
            win_v1644.setProperty("PlexKM.RuntimePollSkipLoggedV1644", "1")
            xbmc.log("[%s] RUNTIME_PLEX_POLL_DISABLED_V1644 next_refresh=kodi_restart" % ADDON_ID, xbmc.LOGINFO)
    except Exception:
        pass
    return

def _install_seek_quick_keymap(reason="service_startup"):
    """Install PKM playback keymap.

    v1386: LEFT/RIGHT quick seek keeps the real VideoOSD open, focuses the seek bar, and uses static PNG high-resolution marker/fill. DialogSeekBar is not redrawn.

    v1375: Kodi can keep the active window as FullscreenVideo even when the
    visible OSD play-button strip is open.  Therefore FullscreenVideo keys go
    through the same tiny dispatcher, but VideoOSD.xml now publishes a real
    Visible property and ENTER clears quick-seek suppression before opening OSD.
    """
    try:
        profile = xbmcvfs.translatePath("special://profile/keymaps")
        if not xbmcvfs.exists(profile):
            xbmcvfs.mkdirs(profile)
        path = profile.rstrip("/\\") + "/plex_km_seek_quick.xml"
        entry = "RunScript(special://home/addons/plugin.video.plex_km/resources/lib/pkm_seek_quick_entry.py,key=%s,source=%s)"
        # v1445: LEFT/RIGHT return through PKM dispatcher so the dynamic
        # bitrate table can select direct Kodi built-in Seek(30/10), not fixed StepForward.
        # v1557: bind only the user's real FullscreenVideo Back/Escape input to
        # the stabilized v1505 live-video fade route.  The route fades a
        # WindowXMLDialog over the running video and issues one native Stop only
        # after full black; the unsafe WindowXML onInit inference stays removed.
        content = """<keymap>
  <!-- v1557: actual fullscreen Back input performs live-video overlay fade, then one native Stop; no forced pause and no onInit heuristic. -->
  <FullscreenVideo>
    <keyboard>
      <backspace>RunPlugin(plugin://plugin.video.plex_km/?action=playback_return_fade_stop&amp;source=fullscreen_keyboard_backspace_v1557)</backspace>
      <escape>RunPlugin(plugin://plugin.video.plex_km/?action=playback_return_fade_stop&amp;source=fullscreen_keyboard_escape_v1557)</escape>
      <browser_back>RunPlugin(plugin://plugin.video.plex_km/?action=playback_return_fade_stop&amp;source=fullscreen_keyboard_browser_back_v1557)</browser_back>
      <left mod="longpress">%s</left>
      <right mod="longpress">%s</right>
      <left>%s</left>
      <right>%s</right>
      <up>%s</up>
      <down>%s</down>
      <return>%s</return>
      <enter>%s</enter>
      <space>%s</space>
    </keyboard>
    <remote>
      <back>RunPlugin(plugin://plugin.video.plex_km/?action=playback_return_fade_stop&amp;source=fullscreen_remote_back_v1557)</back>
      <left mod="longpress">%s</left>
      <right mod="longpress">%s</right>
      <left>%s</left>
      <right>%s</right>
      <up>%s</up>
      <down>%s</down>
      <select>%s</select>
      <enter>%s</enter>
    </remote>
  </FullscreenVideo>
  <VideoOSD>
    <keyboard>
      <return mod="longpress">%s</return>
      <enter mod="longpress">%s</enter>
      <left>left</left>
      <right>right</right>
      <up>up</up>
      <down>down</down>
      <return>select</return>
      <enter>select</enter>
    </keyboard>
    <remote>
      <select mod="longpress">%s</select>
      <enter mod="longpress">%s</enter>
      <left>left</left>
      <right>right</right>
      <up>up</up>
      <down>down</down>
      <select>select</select>
      <enter>select</enter>
    </remote>
  </VideoOSD>
</keymap>
""" % (
            "RunScript(special://home/addons/plugin.video.plex_km/resources/lib/pkm_seek_quick_entry.py,menu=back,source=fullscreen_keyboard_left_longpress)",
            "RunScript(special://home/addons/plugin.video.plex_km/resources/lib/pkm_seek_quick_entry.py,menu=fwd,source=fullscreen_keyboard_right_longpress)",
            entry % ("left", "fullscreen_left"),
            entry % ("right", "fullscreen_right"),
            entry % ("up", "fullscreen_up"),
            entry % ("down", "fullscreen_down"),
            entry % ("enter", "fullscreen_return"),
            entry % ("enter", "fullscreen_enter"),
            entry % ("space", "fullscreen_space"),
            "RunScript(special://home/addons/plugin.video.plex_km/resources/lib/pkm_seek_quick_entry.py,menu=back,source=fullscreen_remote_left_longpress)",
            "RunScript(special://home/addons/plugin.video.plex_km/resources/lib/pkm_seek_quick_entry.py,menu=fwd,source=fullscreen_remote_right_longpress)",
            entry % ("left", "fullscreen_remote_left"),
            entry % ("right", "fullscreen_remote_right"),
            entry % ("up", "fullscreen_up"),
            entry % ("down", "fullscreen_down"),
            entry % ("enter", "fullscreen_remote_select"),
            entry % ("enter", "fullscreen_remote_enter"),
            entry % ("longselect", "videoosd_keyboard_return_longpress"),
            entry % ("longselect", "videoosd_keyboard_enter_longpress"),
            entry % ("longselect", "videoosd_remote_select_longpress"),
            entry % ("longselect", "videoosd_remote_enter_longpress"),
        )
        old = ""
        if xbmcvfs.exists(path):
            try:
                f = xbmcvfs.File(path, "r")
                old = f.read()
                f.close()
            except Exception:
                old = ""
        if old == content:
            xbmc.log("[%s][seek_quick] PKM_SEEK_KEYMAP_READY path=%s reason=%s changed=0 version=v1557 cold_different_movie_resume_serialized=1 real_fullscreen_back_video_fade_then_native_stop=1 no_oninit_stop=1 no_resume_state_reset=1 no_forced_pause=1 v1505_stabilized_dialog_close=1 wall_index_right_align_clock_end=1 wall_index_scroll_sync_dedicated_font_top205=1 wall_index_title_order_safe=1 wall_16x9_top_poster_no_ellipsis=1 new_playback_cache_reset=1 info_back_native_stop=1 info_resume_label_left10=1 pause_workers3_fixed_osd_gray_info_spacing=1 step_menu_focus_no_play_flash=1 home_offline_center_confirmed=1 no_immediate_home_offline_surface=1 step_menu_order_focus_fix=1 workers3_plus_equal_spacing=1 seek_step_menu_equal_spacing=1 pause_workers3_contiguous_test=1 pause_start_from_preserved_cache_end=1 cachebar_cross_seq_monotonic=1 restore_main_videoosd_play_fwd=1 collapsed_seek_menu_hq20=1 pause_cache_display_reset=1 step_menu_excludes_current_manual_step=1 cache_fast_start_no_duplicate_head=1 faint_white_cachebar=1 no_drop=1 restore_osd_meta=1 seek_side_menu=1 fwd30_font_match=1 smooth_cachebar_real_bytes=1 tiny_pause_marker=1 continue_respects_selected_libraries=1 seek_30s_requires_http_trusted_bitrate=1 native_plugin_http_resolve_cache=1 true_kodi_native_playmedia=1 playback_open_network_quiet=1 linear_to_eof_preread_no_cache_button=1 pause_workers3_contiguous=1 instant_visible_marker=1 preserve_seek_cache=1 seek_restart_preread=1 enter_videoosd_restore=1 dynamic_seek_30s_low_10s_high=1 seek_icons_with_s_suffix=1 play_row_aligned=1 real_videoosd_seekbar_focus=1 no_separate_seek_ui=1 static_marker_fill=1 space_pause_osd=1" % (ADDON_ID, path, reason), xbmc.LOGINFO)
            return True
        f = xbmcvfs.File(path, "w")
        f.write(content)
        f.close()
        try:
            xbmc.executebuiltin("Action(reloadkeymaps)")
        except Exception:
            pass
        xbmc.log("[%s][seek_quick] PKM_SEEK_KEYMAP_INSTALLED path=%s reason=%s changed=1 reload=Action(reloadkeymaps) version=v1557 cold_different_movie_resume_serialized=1 real_fullscreen_back_video_fade_then_native_stop=1 no_oninit_stop=1 no_resume_state_reset=1 no_forced_pause=1 v1505_stabilized_dialog_close=1 wall_index_right_align_clock_end=1 wall_index_scroll_sync_dedicated_font_top205=1 wall_index_title_order_safe=1 wall_16x9_top_poster_no_ellipsis=1 new_playback_cache_reset=1 info_back_native_stop=1 info_resume_label_left10=1 pause_workers3_fixed_osd_gray_info_spacing=1 step_menu_focus_no_play_flash=1 home_offline_center_confirmed=1 no_immediate_home_offline_surface=1 step_menu_order_focus_fix=1 workers3_plus_equal_spacing=1 seek_step_menu_equal_spacing=1 pause_workers3_contiguous_test=1 pause_start_from_preserved_cache_end=1 cachebar_cross_seq_monotonic=1 restore_main_videoosd_play_fwd=1 collapsed_seek_menu_hq20=1 pause_cache_display_reset=1 step_menu_excludes_current_manual_step=1 cache_fast_start_no_duplicate_head=1 faint_white_cachebar=1 no_drop=1 restore_osd_meta=1 seek_side_menu=1 fwd30_font_match=1 smooth_cachebar_real_bytes=1 tiny_pause_marker=1 continue_respects_selected_libraries=1 seek_30s_requires_http_trusted_bitrate=1 native_plugin_http_resolve_cache=1 true_kodi_native_playmedia=1 playback_open_network_quiet=1 linear_to_eof_preread_no_cache_button=1 pause_workers3_contiguous=1 instant_visible_marker=1 preserve_seek_cache=1 seek_restart_preread=1 enter_videoosd_restore=1 dynamic_seek_30s_low_10s_high=1 seek_icons_with_s_suffix=1 play_row_aligned=1 real_videoosd_seekbar_focus=1 no_separate_seek_ui=1 static_marker_fill=1 space_pause_osd=1" % (ADDON_ID, path, reason), xbmc.LOGINFO)
        return True
    except Exception as exc:
        try:
            xbmc.log("[%s][seek_quick] PKM_SEEK_KEYMAP_INSTALL_FAILED reason=%s err=%s" % (ADDON_ID, reason, exc), xbmc.LOGWARNING)
        except Exception:
            pass
        return False

def _set_service_stopping(value=True):
    try:
        win = xbmcgui.Window(10000)
        if value:
            win.setProperty("PlexKM.ServiceStopping", "1")
        else:
            win.clearProperty("PlexKM.ServiceStopping")
    except Exception:
        pass


def _service_stopping(monitor=None):
    try:
        if _SERVICE_STOP.is_set():
            return True
    except Exception:
        pass
    try:
        if monitor is not None and monitor.abortRequested():
            return True
    except Exception:
        pass
    try:
        return xbmcgui.Window(10000).getProperty("PlexKM.ServiceStopping") == "1"
    except Exception:
        return False

def _pkm_skin_install_state_v1917():
    installed = False
    try:
        installed = bool(xbmc.getCondVisibility("System.HasAddon(skin.plex.km)"))
    except Exception:
        installed = False
    if not installed:
        try:
            xbmcaddon.Addon("skin.plex.km")
            installed = True
        except Exception:
            installed = False
    try:
        active_skin = str(xbmc.getSkinDir() or "")
    except Exception:
        active_skin = ""
    return installed, active_skin


def _show_pkm_skin_notice_v1917(state):
    try:
        if state == "missing":
            message = "KM 저장소의 외형 > 스킨에서 Plex KM Skin을 설치해 주세요."
        else:
            message = "Plex KM Skin으로 전환해 주세요."
        icon = ADDON.getAddonInfo("icon") or xbmcgui.NOTIFICATION_INFO
        xbmcgui.Dialog().notification("Plex KM", message, icon, 15000, False)
        xbmc.log("[%s] INSTALL_GATE_NOTICE_V1917 state=%s" % (ADDON_ID, state), xbmc.LOGINFO)
    except Exception as exc:
        xbmc.log("[%s] INSTALL_GATE_NOTICE_FAILED_V1917 state=%s err=%s" % (ADDON_ID, state, exc), xbmc.LOGWARNING)


def _wait_for_pkm_skin_active_v1917(monitor):
    """Wait without starting PKM until its skin is installed and active."""
    notified_state = ""
    stable_ready = 0
    last_logged_state = None
    while not monitor.abortRequested() and not _service_stopping(monitor):
        installed, active_skin = _pkm_skin_install_state_v1917()
        modal = _settings_dialog_active()
        active = active_skin == "skin.plex.km"
        ready = bool(installed and active and not modal)
        current_state = (installed, active_skin, modal, ready)
        if current_state != last_logged_state:
            xbmc.log(
                "[%s] INSTALL_GATE_STATE_V1917 installed=%d active_skin=%s modal=%d ready=%d" % (
                    ADDON_ID,
                    1 if installed else 0,
                    active_skin or "-",
                    1 if modal else 0,
                    1 if ready else 0,
                ),
                xbmc.LOGINFO,
            )
            last_logged_state = current_state
        if ready:
            stable_ready += 1
            if stable_ready >= 3:
                xbmc.log(
                    "[%s] INSTALL_GATE_PASS_V1917 stable_samples=%d" % (ADDON_ID, stable_ready),
                    xbmc.LOGINFO,
                )
                return True
        else:
            stable_ready = 0
            if not modal:
                notice_state = "missing" if not installed else "inactive"
                if notice_state != notified_state:
                    _show_pkm_skin_notice_v1917(notice_state)
                    notified_state = notice_state
        if monitor.waitForAbort(0.25):
            return False
    return False

def run():
    monitor = xbmc.Monitor()
    try:
        _SERVICE_STOP.clear()
        _SERVICE_STOP_LOGGED[0] = False
    except Exception:
        pass
    _set_service_window_stopping(False)
    _set_service_stopping(False)
    if not _wait_for_pkm_skin_active_v1917(monitor):
        _request_service_stop("skin_install_gate_abort_v1917")
        return
    xbmc.log(
        "[%s] PKM_PATCH_ACTIVE v1917 bidirectional_install_skin_active_gate" % ADDON_ID,
        xbmc.LOGINFO,
    )
    # v1745: retire the v1742-v1744 sync-to-home cover transaction completely.
    # The v1744 log ended abruptly immediately after HomeFlowApplied, indicating
    # a native Kodi window-stack crash rather than a normal application exit.
    # Clear every legacy transition property before any window can evaluate it.
    try:
        _transition_win_v1745 = xbmcgui.Window(10000)
        for _transition_key_v1745 in (
            "PlexKM.Home.ReturnHomeFocusV1746",
            "PlexKM.Home.ReturnHomeFocusReasonV1746",
            "PlexKM.Home.ReturnMetaPendingV1750",
            "PlexKM.Home.ReturnMetaReasonV1750",
            "PlexKM.Settings.SyncHandoffCoverV1747",
            "PlexKM.Sync.HandoffProbeV1747",
            "PlexKM.Sync.ExitToHomeV1744",
            "PlexKM.Home.ReturnCoverV1744",
            "PlexKM.HomeTransition.HomeFlowAppliedV1744",
            "PlexKM.Sync.ExitToHomeV1743",
            "PlexKM.HomeTransition.ActiveV1743",
            "PlexKM.HomeTransition.HomeFlowAppliedV1743",
            "PlexKM.Sync.ExitToHomeV1742",
            "PlexKM.HomeTransition.ActiveV1742",
            "PlexKM.HomeTransition.HomeFlowAppliedV1742",
        ):
            _transition_win_v1745.clearProperty(_transition_key_v1745)
        xbmc.log("[%s] PKM_SYNC_HOME_TRANSITION_STATE_CLEARED_V1745 mode=direct_no_fade_no_cover" % ADDON_ID, xbmc.LOGINFO)
    except Exception:
        pass
    _ensure_kodi_splash_disabled_v1737(reason="service_startup_v1737")
    if pkm_spinner:
        try:
            pkm_spinner.apply_global_properties(reason="service_startup_v1636")
        except Exception:
            pass
    _register_subtitle_font_on_startup(reason="service_startup_v1099")
    _install_seek_quick_keymap(reason="service_startup_v1379")
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1737 disable_kodi_core_splash_next_launch" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1738 recommend_benchmark_timing_logs" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1739 info_cast_first_paint_and_sync_confirm_action_fix" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1740 sync_completion_main_thread_modal_root_fix" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1741 completion_fade_full_progress_quickmode_group" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1745 sync_home_direct_no_fade_no_cover_native_crash_rollback" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1746 sync_progress_atomic_handoff_and_home_focus" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1747 cached_and_uncached_sync_progress_single_handoff_window_trace" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1748 library_selection_focus_restore_after_remove_confirm" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1749 home_return_wait_menu_and_first_meta_commit" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1750 home_return_focus_single_apply_meta_async_no_search_snapback" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1751 home_return_meta_commit_before_single_home_focus" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1752 library_sync_live_home_section_refresh_before_focus" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1753 library_operation_completion_confirm_then_home" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1754 library_completion_modal_before_return_and_atomic_home_sidebar_apply_spinner" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1755 library_home_apply_percent_progress_focus_wakeup_and_timeout_guard" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1756 home_row_control_readiness_root_fix_no_false_75_percent_wait" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1757 home_widgets_atomic_precompose_and_remove_legacy_home_wall_fallback" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1758 sidebar_content_reverse_slide_sync_no_overlap" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1759 sidebar_expand_delayed_reveal_home_scene_fast_clear_no_overlap" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1760 search_best_home_poster_geometry_compact_more_labels_info_open_before_search_reset" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1761 search_focus_home_style_thin_frame_six_columns_compact_labels" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1765 search_view_explicit_top_layout_centered_focus_gray_best_card" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1762 search_all_posters_focus_enlarge_exact_home_best_geometry_next_row_peek" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1763 search_scope_movie_default_tvshow_all_tabs" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1766 search_scope_single_toggle_top_compact_center_focus_layout" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1767 search_best_poster_lowered_center_focus_safe_label_gap" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1768 search_more_label_raise_and_compact_poster_title_gap", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1769 search_more_label_lower_and_second_row_viewport_to_screen_bottom", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1770 search_more_title_clip_normal_focus_only_marquee", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1771 search_info_action_select_root_fix_best_label_raise_more_label_lower", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1772 search_info_preserve_explicit_listitem_root_fix", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1773 search_info_fast_open_and_back_restore_search", xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1774 search_info_fast_cast_names_without_image_gate" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1775 sqlite_wal_busy_timeout_and_tv_chosung_scope_sql" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1776 service_startup_logger_nameerror_fix" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1778 search_info_cast_local_cache_root_and_search_back_snapshot" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1777 search_info_background_cast_photo_publish" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1783 search_cast_latest_query_cancel_four_workers_short_speculative_timeout" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1784 search_best_cast_exclusive_first_lane" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1791 sidebar_swap_frame_settle_tv_info_nonblocking_episode_local_visible_atomic", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1793 section_poster_foreground_hidden_bank_no_placeholder_atomic", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1794 section_readiness_timeout_safe_fallback_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1795 section_ui_publish_gate_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1796 section_ui_wait_gate_all_hidden_bank_rebuilds", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1797 section_ui_wait_gate_render_invariant_movie_early_return", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1798 section_gate_visibility_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1799 section_home_genre_parity_from_local_index", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1801 universal_genre_inheritance_startup_integrity_restore", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1802 remaining_time_badge_opaque_black", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1803 remaining_time_badge_dynamic_width_right_padding", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1805 tv_episode_info_remaining_time_badge", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1806 tv_episode_remaining_badge_contiguous_dynamic_layout", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1808 tv_episode_remaining_badge_top236_baseline_align", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1809 episode_info_home_metadata_row_parity", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1810 episode_info_actual_rail_canonical_metadata_row", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1812 episode_info_home_canonical_row_skin_binding", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1813 section_prewarm_foreground_cooperative_pause_resume", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1811 episode_rail_restore_keep_info_metadata_parity", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1804 universal_home_section_metadata_parity_content_rating_imdb", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1816 canonical_duplicate_movie_metadata_parity", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1817 startup_canonical_movie_bulk_index_no_per_item_sql", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1818 added_library_confirm_default_sync_focus", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1819 library_selection_sync_later_transactional_rollback", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1822 complete_category_tab_sort_dropdown_cine21_watcha_imdb", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1824 category_to_library_ready_wall_reuse_syntax_fix", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1832 category_reentry_collapse_filter_sort_count_header", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1834 category_filter_section_owner_destination_tab_restore", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1835 post_reveal_new_movie_episode_notice_added_only", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1836 certification_never_imdb_fallback_and_sidebar_genre_reset", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1837 large_library_focus_metadata_debounce_and_windowed_restore", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1838 kodi_gui_thread_safety_large_wall_crash_stop", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1839 newly_added_library_cold_gate_after_playback", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1840 sidebar_scene_nonblocking_poster_cache_and_stability_audit", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1841 android_lifecycle_atomic_scene_stability", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1842 startup_zero_delay_waitforabort_deadlock_fix", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1843 infotagvideo_explicit_setters_no_listitem_setinfo", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1844 section_ab_bank_owner_guard_forced_rebuild_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1848 startup_logo_then_segmented_real_progress_no_spinner", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1850 sidebar_kodi_xml_single_focus_owner_no_python_runtime_recovery", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1852 section_tabs_kodi_focus_then_click_no_onfocus_mutation", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1855 inline_sort_dropdown_below_button_no_modal", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1856 inline_sort_dropdown_compact_right_aligned", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1858 inline_sort_dropdown_top_layer_enter_apply_restore", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1860 inline_sort_fixed_kodi_buttons_exact_apply_real_version_bump", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1861 sort_bitrate_full_label_fixed_white_bar_width", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1862 first_viewport_local_poster_gate_library_and_recommend", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1863 library_wall_transition_gate_and_xml_sidebar_return_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1864 sidebar_entry_preserve_current_library_mode", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1865 library_first12_foreground_local_then_down_chunk", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1866 library_first12_exact_texture_atomic_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1867 library_first12_progressive_late_fill_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1868 library_first12_atomic_scene_cache_append_progressive_visual_superseded_v1883", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1869 library_wall_append_preserve_native_column_after_down", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1870 tv_library_season_folders_open_selected_episode_info", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1871 tv_season_first12_cached_prewarm_fast_jpeg_draft_no_worker_storm", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1872 service_startup_logger_nameerror_fix", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1873 category_filtered_wall_sidebar_reentry_preserve_until_sidebar_selection_change", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1874 startup_progress_lower_right_x85_y91", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1875 search_selected_cast_direct_lane_fast_known_thumbs", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1876 cast_missing_thumb_local_reuse_no_plex_people_network", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1877 search_visible_poster_priority_no_lower_cast_storm", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1878 search_cast_focus_settled_only_no_missing_portrait_scan", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1879 search_small_transcode_visible_cache_exact_incremental_index", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1880 startup_progress_original_center_logo_width_440", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1881 search_poster_visible_texture_complete_timing", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1882 cast_placeholder_bg_lighter_focus_scale", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1883 global_busy_single_broker_tv_info_no_cover_no_mask_local_first_search_index_movie_show_only_actor_actual_focus_debounce_startup_bar_y634", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1884 global_busy_single_modal_xml_input_owner_tv_transaction_restore_playback_return_atomic", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1885 global_busy_active_window_renderer_no_external_dialog_no_white_wash", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1886 tv_info_active_ab_buffer_focus_recovery_no_hidden_5712", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1887 sidebar_native_selection_content_owner_atomic_guard", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1889 startup_logo_left_to_right_gold_fill_no_bar", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1890 startup_logo_gold_fill_correct_source_bbox_visible_slices", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1891 startup_logo_linear_1pct_20ms_fill_100_slices", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1892 startup_logo_white_base_slow_smooth_gold_fill", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1893 startup_logo_native_reveal_continuous_gold_fill", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1894 startup_logo_direct_native_progress_percent_binding", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1906 sidebar_menu_refresh_latest_only_nonreentrant_ab_render_cancel_fail_closed", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1907 library_sort_meta_bounded_two_line_no_ellipsis_no_overlap", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1909 sort_button_longest_label_fixed_width_font_parity_no_ellipsis", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1910 library_title_one_line_focus_scroll_sort_meta_direct_below", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1912 wall_sort_font_title_parity_relative_time_days_under10_weeks_4weeks_month", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1915 library_rating_key_versions_keep_all_resume_progress_all_sorts", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1888 sort_dropdown_anchor_to_sort_button_sidebar_native_offset", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1822 section_category_tab_genre_cards_filtered_wall", xbmc.LOGINFO)
    try:
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1613 recommend_widgets_selected_library_pool_only_ab_v1612_unchanged" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1614 sidebar_true_ab_nonzero_render_settle_no_old_poster_flash" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1615 sidebar_true_ab_first_visit_composed_reveal_no_plate" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1616 sidebar_true_ab_movie_full_compose_bankB_nav_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1617 section_ab_canonical_20row_schema_no_silent_truncation" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1619 startup_atomic_gate_and_section_meta_bank_single_commit_no_cover" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1620 startup_once_completed_scene_cache_fast_revisit_visual_superseded_v1883" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1621 section_previous_scene_session_immutable_fast_revisit_visual_superseded_v1883" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1622 section_delayed_visual_policy_superseded_by_global_broker_v1883" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1632 playback_return_session_scene_cache_no_live_sync_rebuild" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1633 audio_top_menu_focus_same_track_no_decoder_restart" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1634 audio_tab_focus_auto_activate_up_to_tabs_down_once_no_enter" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1635 root_playback_single_http_reader_postplayback_section_atomic_no_spinner" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1636 apple_ring_spinner_shared_size_profile_small64_medium128_large256" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1637 videoosd_bidirectional_subtitle_audio_resolution_video_stream_info_menu" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1638 stream_info_runtime_fps_hdr_decoder_compact_osd_panel_round_focus" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1639 info_home_rating_stack_autocollapse_localized_genre" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1640 info_movie_meta_title_gap_cine21_optical_align_summary_spacing" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1641 info_cine21_logo_left_edge_align" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1642 home_two_phase_progressive_no_reset_shared_watcha_stable_focus_cast_only" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1644 startup_plex_snapshot_all_sidebar_full_scene_before_reveal_runtime_updates_off_wall_poster_ahead" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1645 startup_no_cine21_post_reveal_idle_small_batch_next_start_apply" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1646 startup_atomic_release_worker_scope_fix_cursor_hidden_home_flash_block" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1647 local_home_under3s_network_and_sidebar_post_reveal_pointer_off" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1703 native_edit_physical_typing_unique_nested_dialog_parent_focus_restore" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] SERVICE_SHUTDOWN_GUARD_ACTIVE v1132" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1290 offline_skip_all_updates home_first_probe" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1314 connection_failure_hide_fanart_notice_only" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1315 sidebar_cached_posters_no_placeholder_fast_reveal" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1318 section_recommend_home_viewport_clip_no_tab_overlap" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1325 recent_added_desc_default" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1330 sync_detail_index_root_fix_no_info_direct_repair" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1331 inline_info_art_auth_focus_repair" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1332 info_cast_previsible_plex_cache_circle_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1333 unified_info_cast_plex_source_movie_tv" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1334 info_cast_property_scope_sync" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1335 info_open_fast_cast_background_repair" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1336 visible_focus_cast_prewarm_local_png" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1337 info_first_paint_cast_gate_no_after_popin" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1338 visible_widgets_cast_cache_no_info_gate" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1339 visible_budget_all_sections_cast_cache" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1340 priority_cast_cache_negative_queue" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1341 taste_continue_cast_priority_hq_placeholder" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1342 duplicate_resume_cast_thumb_source" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1343 continue_canonical_cast_source_single_placeholder_ring" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1344 continue_recommend_source_people_exact_thumb" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1350 cast_avatar_focus_scaled_geometry_single_source" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1351 cast_cache_legacy_geometry_reject_focus_consistent" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1352 cast_focus_ring_slightly_larger" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1353 cast_focus_ring_276_hq" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1367 info_fast_direct_playback" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1368 player_osd_title_metadata" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1369 plex_style_player_osd_title_meta" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1370 update_notice_only_when_needed" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1371 player_osd_enter_and_navigation_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1372 player_osd_dispatcher_nav_after_seek" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1373 update_notice_actual_rows_home_only" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1374 fullscreen_seek_restore_after_osd_nav" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1375 player_osd_real_visible_enter_seek_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1377 plex_style_seek_overlay_corrected" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1380 real_videoosd_seekbar_navigation_gold_nib" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1381 offline_connection_sidebar_settings_focus" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1382 offline_settings_fast_no_network" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1383 seekbar_focus_gold_nib_on_bar_end" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1384 static_png_seekbar_nib_no_righttexture" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1385 static_png_seekbar_marker_visible_on_bar_end" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1387 seekbar_white_marker_full_baseline" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1388 seekbar_gray_marker_full_baseline" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1389 seekbar_focus_strong_yellow_option1" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1390 suppress_kodi_dialogseekbar_during_pkm_seek" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1391 native_dialogseekbar_hard_disabled" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1392 native_volume_osd_hard_disabled" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1393 seekbar_focus_color_restore_target_fill" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1394 native_busy_spinner_osd_hard_disabled" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1395 seek_target_latch_no_backtrack" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1396 fullscreen_cache_dotring_spinner" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1397 fullscreen_cache_dotring_spinner_visible_fast" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1399 fullscreen_cache_donutring_hq_path_aligned" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1401 user_spinner_frames_zip_encoding_fixed" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1402 subtitle_sample_cinema_font_ascii_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1403 subtitle_sample_cinema_no_duplicate_font" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1404 cinema_font_single_skin_ascii_source" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1405 dynamic_seek_directional_debounce_icons" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1407 discard_v1406_restore_playback_safe" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1411 playback_quiet_seek_probe_throttle" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1414 native_playback_stop_revert" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1415 native_opening_spinner_display_only" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1416 spinner_arc_v2_frames_replace" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1417 post_playback_sidebar_refresh" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1418 sidebar_focus_force_clear_inline_info" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1419 spinner_delay_fast_skip_hold" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1420 spinner_avstarted_fast_skip_early_started_fix" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1421 cinematic_spinner_fade_space_pause_osd" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1425 seek_coldcache_profile_fwd10_mid5_hi3_back10_no_ready_poll" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1426 osd_long_jump_30m_buttons_keep_videoosd" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1427 osd_jump_30s_range_prewarm_under3s_target" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1428 osd_jump_30s_immediate_no_prewarm_keep_short_seek_table" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1429 native_kodi_seek_actions_no_pkm_seektime" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1459 smooth_cachebar_real_bytes_tiny_pause_marker_continue_watching_respects_selected_libraries_settings_quiet_no_background_prewarm" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1456 seek_30s_requires_http_trusted_bitrate_native_playback_locked_plugin_url_resolved_for_cachebar_no_python_player_play_preserve_seek_cache_instant_visible_marker_pause_workers2_contiguous_pale_yellow_no_cache_button_seek_10s_default_30s_only_trusted_http" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1460 seek_side_menu_skin_plus_pkm_fwd30_font_match_native_seek" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1495 wall_index_right_align_clock_end_v1494_scroll_sync_dedicated_font_top205_v1492_title_order_safe_v1491_right_align_new_playback_cache_reset_info_back_native_stop_info_resume_label_left10_pause_workers3_fixed_osd_gray_info_spacing_step_menu_focus_no_play_flash_home_offline_center_confirmed_no_immediate_home_surface_step_menu_order_focus_fix_pause_workers3_seek_menu_equal_spacing_pause_start_from_preserved_cache_end_cachebar_cross_seq_monotonic_restore_main_videoosd_play_pause_fwd_collapsed_seek_menu_hq20" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1506 info_resume_threshold60_seek_fix_v1505_pass_fade" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1545 second_play_gui_thread_race_fix_playstate_refresh_deferred_clean_session_plain_native_stop" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1548 verified_resume_seek_retry_no_zero_timeline_onfocus_pos_fix_v1547_resolver_boundary" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1549 no_oninit_auto_stop_event_driven_opening_cover_no_info_flash" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1550 actual_fullscreen_back_plain_stop_no_overlap_resume_unchanged" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1553 native_resume_real_totaltime_no_service_seek" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1554 sync_commit_widget_dirty_guarantee_gui_thread_refresh_new_items" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1555 sync_widget_atomic_old_row_cover_no_blink_hidden_reentry_fallback" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1556 sidebar_widget_atomic_no_placeholder_no_fade" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1612 sidebar_true_ab_hidden_target_full_stack_crossfade" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1557 live_video_return_fade_v1505_restored_no_forced_pause_stop_after_black" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1564 videoosd_seek_round_icons_exact_pair_geometry" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1567 tv_info_field_identity_korean_season_episode_raw_episode_index" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1568 tv_episode_summary_selected_item_no_stale_fallback_body_down18" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1571 content_rating_age_only_no_cheongbul_home_info_consistent" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1572 home_genre_below_meta_summary_720px_three_lines" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1573 home_summary_real_three_line_viewport_720px_python_ellipsis" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1574 home_genre_rating_summary_reserved_vertical_slots" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1575 home_hero_left_align_title_gap_rating_slots_small_remaining_font_ring" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1576 home_remaining_font17_ring22_skin_defined" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1578 home_rating_row_down16_summary_follow" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1551 cold_different_movie_resume_seek_serialized_preread_block_spinner_until_verified" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1552 native_resume_single_fallback_seek_no_timer_retry" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_NATIVE_PLAYBACK_LOCK_V1455 rule=Info/Main playback must use PlayMedia(plugin://...action=play) + setResolvedUrl; cache/pre-read may resolve plugin URL to HTTP internally only; do_not_change_playback_to_xbmc_Player_play_or_direct_http" % ADDON_ID, xbmc.LOGINFO)
        try:
            _w = xbmcgui.Window(10000)
            _w.clearProperty("PlexKM.Playback.NativeOpening")
            _w.clearProperty("PlexKM.Playback.NativeOpening.Pending")
            _w.clearProperty("PlexKM.Playback.NativeOpening.HoldClear")
            _w.clearProperty("PlexKM.Playback.NativeOpening.WaitResumeV1551")
            _w.clearProperty("PlexKM.Playback.NativeOpening.ResumeVerifiedHoldV1551")
            _w.clearProperty("PlexKM.Playback.NativeOpening.RatingKey")
            _w.clearProperty("PlexKM.Playback.NativeOpening.Token")
            _w.clearProperty("PlexKM.Playback.NativeOpening.Source")
            _w.clearProperty("PlexKM.Playback.NativeOpening.ArmedAtMs")
            _w.clearProperty("PlexKM.Playback.NativeOpening.ShownAtMs")
            xbmc.log("[%s] PKM_V1420_CLEAR_NATIVE_OPENING_SPINNER_PROPS" % ADDON_ID, xbmc.LOGINFO)
        except Exception:
            pass
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1386 seekbar_marker_fill_no_osd_close" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1349 unified_cast_placeholder_photo_ring_geometry" % ADDON_ID, xbmc.LOGINFO)
        xbmc.log("[%s] PKM_PATCH_ACTIVE v1348 cast_focus_ring_match_photo_inside" % ADDON_ID, xbmc.LOGINFO)
    except Exception:
        pass
    playback_monitor = None
    core = None

    try:
        core = _load_core()
        playback_monitor = PlexKMPlaybackMonitor(core, monitor)

        # v1289: never block PKM Home autostart on Plex play-state pull.
        # If PMS is stopped, sync_play_state_from_plex_light() waits for the
        # /library/onDeck network timeout.  Home must open first from the local
        # DB and a fast sticky offline notice must appear independently.
        # Play-state pull is started below after Home autostart request.
        xbmc.log("[%s] STARTUP_PLAYSTATE_LIGHT_DEFERRED reason=home_first_v1289" % ADDON_ID, xbmc.LOGINFO)

        # v474: Never block PKM Home autostart on the full metadata refresh.
        # v473 ran ensure_startup_cache_ready() synchronously here.  With large TV
        # libraries that leaves the service inside STARTUP_SYNC_REFRESH for a long
        # time and _autostart_home_window() is not reached, so PKM Home never opens.
        # Startup sync remains enabled, but it is launched after Home autostart as a
        # background data task.
    except Exception as exc:
        xbmc.log("[%s] service init failed: %s" % (ADDON_ID, exc), xbmc.LOGERROR)

    # v1310: if the configured Plex server/token differs from the DB cache,
    # mark Home as server-switch-pending before opening it so stale widgets are
    # never shown while the new server sections/default 3 libraries are rebuilt.
    if core and not _service_stopping(monitor):
        _startup_server_switch_guard_v1310(core, monitor)

    # v096: start Plex KM Home automatically when Kodi reaches Home.
    if not _service_stopping(monitor):
        _autostart_home_window(monitor)

    # v1644: only the fast health probe remains independent.  Continue-watching
    # playstate is pulled synchronously by the opaque startup-cover pipeline so
    # Home can never be revealed from an older preload file.
    if core and not _service_stopping(monitor):
        _startup_fast_plex_probe(core, monitor, timeout_sec=1.15)

    # v474: run Plex metadata refresh in the background so Home entry is not blocked.
    if core and not _service_stopping(monitor):
        _startup_sync_background(core, monitor)

    # v921: Cine21 update is not scheduled from the Kodi runtime service.
    # Cine21 refresh must be an explicit/manual or sync-stage DB job, not a timed UI background task.

    xbmc.log("[%s] PKM_PATCH_ACTIVE v1686 token_auth_manual_equivalent_single_library_owner" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1697 spinner_inplace_square_fullfill_action_button_muted_border" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1699 kodi_native_settings_navigation_no_python_updown" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1692 pkm_action_buttons_full_white_box_solid_gold_focus", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1693 settings_menu_plex_spinner_only_apple_ring_size_large_medium_small", xbmc.LOGINFO)
    xbmc.log("[%s] PKM_PATCH_ACTIVE v1691 actionable_rows_only_home_user_square_confirm" % ADDON_ID, xbmc.LOGINFO)
    xbmc.log("[%s] WindowXML wall mode active; old Home lazy wall monitor disabled" % ADDON_ID, xbmc.LOGINFO)
    _last_update_poll = time.time()
    _poll_worker_running = [False]

    def _start_poll_worker():
        if _poll_worker_running[0] or _service_stopping(monitor):
            return
        _poll_worker_running[0] = True

        def _worker():
            try:
                if not _service_stopping(monitor):
                    _poll_incremental_updates(core, monitor, min_interval_sec=120)
            finally:
                _poll_worker_running[0] = False

        t = threading.Thread(target=_worker, name="PlexKMServicePoll")
        t.daemon = True
        t.start()

    while not monitor.abortRequested():
        seek_quick_active = False
        try:
            if playback_monitor:
                playback_monitor.tick()
        except Exception as exc:
            xbmc.log("[%s] playback monitor tick failed: %s" % (ADDON_ID, exc), xbmc.LOGWARNING)
        try:
            if pkm_seek_quick:
                seek_quick_active = bool(pkm_seek_quick.service_tick(monitor))
        except Exception as exc:
            xbmc.log("[%s][seek_quick] PKM_SEEK_SERVICE_TICK_FAILED: %s" % (ADDON_ID, exc), xbmc.LOGWARNING)
        try:
            now = time.time()
            if core and (now - _last_update_poll) >= 120:
                _last_update_poll = now
                _start_poll_worker()
        except Exception as exc:
            xbmc.log("[%s] startup update poll failed: %s" % (ADDON_ID, exc), xbmc.LOGWARNING)
        wait_interval = 0.05 if seek_quick_active else 0.25
        if monitor.waitForAbort(wait_interval):
            _request_service_stop("monitor_abort")
            break

    _request_service_stop("run_exit")
    try:
        if playback_monitor:
            playback_monitor.shutdown_fast()
    except Exception:
        pass
    try:
        xbmc.log("[%s] SERVICE_STOP_DONE quick_exit=1" % ADDON_ID, xbmc.LOGINFO)
    except Exception:
        pass


if __name__ == "__main__":
    run()

try:
    import xbmc
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1347 cast_focus_ring_inside_placeholder', xbmc.LOGINFO)
except Exception:
    pass


try:
    import xbmc
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1579 home_rating_dynamic_full_cine21_watcha_imdb', xbmc.LOGINFO)
except Exception:
    pass


try:
    import xbmc
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1580 home_rating_existing_icons_dynamic_segments', xbmc.LOGINFO)
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1582 cine21_match_test_full_scores_clear_status_labels', xbmc.LOGINFO)
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1583 cine21_status_simple_vertical_four_values', xbmc.LOGINFO)
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1584 cine21_match_test_left_shift_full_expert_label', xbmc.LOGINFO)
    xbmc.log('[plugin.video.plex_km] PKM_PATCH_ACTIVE v1587 external_rating_hierarchy_unified_provider_menus_strict_build_filenames', xbmc.LOGINFO)
except Exception:
    pass

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1626 videoosd_screen_mode_cycle_center_toast_no_more", xbmc.LOGINFO)
xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1628 view_mode_labels_explicit_no_ellipsis", xbmc.LOGINFO)

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1627 videoosd_cycle_current_only_keep_pkm_viewmode_and_all_media_default", xbmc.LOGINFO)

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1779 search_info_back_topmost_owner_restore_search", xbmc.LOGINFO)

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1780 search_info_use_home_cast_first_paint_path", xbmc.LOGINFO)
xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1781 search_results_idle_cast_prewarm_nonblocking_info_open", xbmc.LOGINFO)

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1782 search_visible_cast_prewarm_actual_priority_queue", xbmc.LOGINFO)

xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1785 search_best_direct_lane_home_info_isolation", xbmc.LOGINFO)


try:
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1788 episode_info_atomic_thumb_bank_and_diagnostics", xbmc.LOGINFO)
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1789 episode_exact_count_no_fixed_placeholder_and_sidebar_first_row_texture_prewarm", xbmc.LOGINFO)
except Exception:
    pass

# v1790 dynamic library scene reconcile

try:
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1792 dynamic_sidebar_viewport_texture_warm_and_tv_cast_after_rows", xbmc.LOGINFO)
except Exception:
    pass
try:
    xbmc.log("[plugin.video.plex_km] PKM_PATCH_ACTIVE v1911 tv_show_sort_three_line_relative_hours_no_ellipsis", xbmc.LOGINFO)
except Exception:
    pass

