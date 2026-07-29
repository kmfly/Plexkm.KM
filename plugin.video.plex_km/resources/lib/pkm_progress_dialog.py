# -*- coding: utf-8 -*-
"""PKM sync/progress WindowXMLDialog helpers.

This module is split from ``default.py`` to keep modal progress UI isolated
from plugin routing, cache/sync logic, and Home Window startup flow.

Rules for this module:
- do not import ``default.py``;
- do not control Home/Section focus/navigation;
- expose only small progress-dialog compatible helpers used by sync code.
"""
from __future__ import absolute_import, unicode_literals

import threading
import time
import traceback

import xbmc
import xbmcaddon
import xbmcgui

ADDON_ID = "plugin.video.plex_km"
ADDON = xbmcaddon.Addon(id=ADDON_ID)
ADDON_NAME = ADDON.getAddonInfo("name")


def _log(message, level=xbmc.LOGINFO):
    try:
        xbmc.log("[%s] %s" % (ADDON_ID, message), level)
    except Exception:
        pass



def _window_stack_text_v1747():
    base_id = -1
    dialog_id = -1
    try:
        base_id = int(xbmcgui.getCurrentWindowId())
    except Exception:
        pass
    try:
        dialog_id = int(xbmcgui.getCurrentWindowDialogId())
    except Exception:
        pass
    visible = []
    for wid in (13030, 13031, 13032):
        try:
            value = 1 if xbmc.getCondVisibility("Window.IsVisible(%d)" % wid) else 0
        except Exception:
            value = -1
        visible.append("%d=%s" % (wid, value))
    return "base=%s dialog=%s visible=%s" % (base_id, dialog_id, ",".join(visible))


def _display_text_for_kodi(value):
    """Normalize Plex library title separators for Kodi WindowXML text rendering."""
    text = str(value or "")
    try:
        table = {
            ord("\u007C"): "|",
            ord("\u00A6"): "|",
            ord("\u01C0"): "|",
            ord("\u2016"): "|",
            ord("\u2223"): "|",
            ord("\u2225"): "|",
            ord("\u23AA"): "|",
            ord("\u23D0"): "|",
            ord("\u2502"): "|",
            ord("\u2503"): "|",
            ord("\u2758"): "|",
            ord("\u2759"): "|",
            ord("\u275A"): "|",
            ord("\u3163"): "|",
            ord("\u4E28"): "|",
            ord("\uFF5C"): "|",
            ord("\uFFE8"): "|",
        }
        return text.translate(table)
    except Exception:
        return text


class PKMSyncProgressDialog(xbmcgui.WindowXMLDialog):
    """PKM-styled async sync progress dialog."""
    CANCEL_ID = 300
    PROGRESS_ID = 20

    def __init__(self, *args, **kwargs):
        self.heading = kwargs.pop("heading", ADDON_NAME)
        self.message = kwargs.pop("message", "")
        self.percent = int(kwargs.pop("percent", 0) or 0)
        self._canceled = False
        self._shown = False
        self._closed = False
        self._progress_control = None
        self._modal_thread = None
        self._init_event = threading.Event()
        self._completed = False
        self._confirmed = False
        self._confirm_event = threading.Event()
        super(PKMSyncProgressDialog, self).__init__(*args, **kwargs)

    def _split_message(self, message):
        parts = [x for x in _display_text_for_kodi(message).split("\n")]
        return (parts[0] if len(parts) > 0 else "", parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else "")

    def _apply_props(self):
        try:
            line1, line2, line3 = self._split_message(self.message)
            percent_text = str(max(0, min(100, int(self.percent))))
            # Pre-seed and update the Home-window properties used by the XML.
            # This avoids a blank black dialog frame while WindowXMLDialog onInit
            # catches up after a modal transition.
            try:
                gwin = xbmcgui.Window(10000)
                gwin.setProperty("PlexKM.Sync.Title", _display_text_for_kodi(self.heading or ADDON_NAME))
                gwin.setProperty("PlexKM.Sync.Line1", line1)
                gwin.setProperty("PlexKM.Sync.Line2", line2)
                gwin.setProperty("PlexKM.Sync.Line3", line3)
                gwin.setProperty("PlexKM.Sync.Percent", percent_text)
                gwin.setProperty("PlexKM.Sync.ActionHint", "확인 후 홈으로 이동" if self._completed else "취소로 중단")
                gwin.setProperty("PlexKM.Sync.ButtonLabel", "확인" if self._completed else "취소")
                gwin.setProperty("PlexKM.Sync.Completed", "1" if self._completed else "")
            except Exception:
                pass
            self.setProperty("PlexKM.Sync.Title", _display_text_for_kodi(self.heading or ADDON_NAME))
            self.setProperty("PlexKM.Sync.Line1", line1)
            self.setProperty("PlexKM.Sync.Line2", line2)
            self.setProperty("PlexKM.Sync.Line3", line3)
            self.setProperty("PlexKM.Sync.Percent", percent_text)
            self.setProperty("PlexKM.Sync.ActionHint", "확인 후 홈으로 이동" if self._completed else "취소로 중단")
            self.setProperty("PlexKM.Sync.ButtonLabel", "확인" if self._completed else "취소")
            self.setProperty("PlexKM.Sync.Completed", "1" if self._completed else "")
        except Exception:
            pass
        # Do not call getControl() before WindowXMLDialog.onInit().
        # Kodi logs "EXCEPTION: Non-Existent Control 20" even when Python catches
        # the exception, so progress controls are touched only after init.
        try:
            if not self._shown or not self._init_event.is_set():
                return
            if self._progress_control is None:
                self._progress_control = self.getControl(self.PROGRESS_ID)
            self._progress_control.setPercent(max(0, min(100, int(self.percent))))
        except Exception:
            pass

    def onInit(self):
        _log("PKM_SYNC_PROGRESS_ONINIT_V1747 %s shown=%d" % (_window_stack_text_v1747(), 1 if self._shown else 0))
        try:
            xbmcgui.Window(10000).clearProperty("PlexKM.Settings.SyncHandoffCoverV1747")
            _log("PKM_SYNC_HANDOFF_COVER_CLEAR_V1747 source=progress_oninit")
        except Exception:
            pass
        try:
            self._progress_control = self.getControl(self.PROGRESS_ID)
        except Exception:
            self._progress_control = None
        self._apply_props()
        try:
            self.setFocusId(self.CANCEL_ID)
        except Exception:
            pass
        try:
            self._init_event.set()
        except Exception:
            pass

    def _modal_runner(self):
        _log("PKM_SYNC_PROGRESS_MODAL_BEGIN_V1747 %s" % _window_stack_text_v1747())
        try:
            self.doModal()
        except Exception:
            _log("PKM_SYNC_PROGRESS_MODAL_FAILED\n%s" % traceback.format_exc(), xbmc.LOGWARNING)
        finally:
            try:
                xbmcgui.Window(10000).clearProperty("PlexKM.Settings.SyncHandoffCoverV1747")
            except Exception:
                pass
            _log("PKM_SYNC_PROGRESS_MODAL_END_V1747 %s" % _window_stack_text_v1747())
            self._closed = True
            try:
                self._init_event.set()
            except Exception:
                pass

    def create(self, heading, message=""):
        self.heading = _display_text_for_kodi(heading or ADDON_NAME)
        self.message = _display_text_for_kodi(message or "")
        self.percent = 0
        self._canceled = False
        self._closed = False
        self._completed = False
        self._confirmed = False
        try:
            self._confirm_event.clear()
        except Exception:
            pass
        self._apply_props()
        _log("PKM_SYNC_PROGRESS_CREATE_BEGIN_V1747 %s shown=%d heading=%s" % (
            _window_stack_text_v1747(), 1 if self._shown else 0,
            str(self.heading or "").replace(" ", "_")
        ))
        if not self._shown:
            try:
                self._shown = True
                self._modal_thread = threading.Thread(target=self._modal_runner, name="PlexKMSyncProgress", daemon=True)
                self._modal_thread.start()
                _log("PKM_SYNC_PROGRESS_CREATE_ASYNC_V1747 wait_oninit_ms=0 %s" % _window_stack_text_v1747())
            except Exception:
                _log("PKM_SYNC_PROGRESS_SHOW_FAILED\n%s" % traceback.format_exc(), xbmc.LOGWARNING)
        self._apply_props()

    def update(self, percent, message=""):
        self.percent = int(percent or 0)
        if message is not None:
            self.message = _display_text_for_kodi(message)
        self._apply_props()
        try:
            xbmc.sleep(1)
        except Exception:
            pass

    def iscanceled(self):
        return bool(self._canceled)

    def close_and_wait_v1740(self, timeout=2.0):
        """Close the non-interactive progress modal and wait for its owner thread.

        The active sync progress window is intentionally displayed by a helper
        thread so the synchronous library scan can keep updating it.  That
        helper-thread modal must be fully gone before an interactive completion
        dialog is opened on the caller thread.
        """
        try:
            self.close()
        except Exception:
            pass
        self._closed = True
        thread = self._modal_thread
        if thread is not None and thread is not threading.current_thread():
            try:
                thread.join(max(0.0, float(timeout or 0.0)))
            except Exception:
                pass
        alive = bool(thread is not None and thread.is_alive())
        _log("PKM_SYNC_PROGRESS_CLOSE_FOR_COMPLETION_V1740 modal_thread_alive=%d" % (1 if alive else 0))
        return not alive

    def complete_and_wait(self, heading, message=""):
        """Keep the existing progress dialog open as the completion screen.

        The sync worker returns only after the user explicitly presses 확인.
        This prevents Home from being exposed while the first-run transaction is
        still finalising its recommendation index and runtime settings.
        """
        self.heading = _display_text_for_kodi(heading or ADDON_NAME)
        self.message = _display_text_for_kodi(message or "")
        self.percent = 100
        self._completed = True
        self._canceled = False
        self._confirmed = False
        try:
            self._confirm_event.clear()
        except Exception:
            pass
        self._apply_props()
        try:
            if self._shown and self._init_event.is_set():
                self.setFocusId(self.CANCEL_ID)
                # Re-apply once after Kodi has consumed the completion property
                # change.  This keeps the single button focused on Windows where
                # the progress control previously retained keyboard ownership.
                xbmc.sleep(20)
                self.setFocusId(self.CANCEL_ID)
        except Exception:
            pass
        _log("PKM_SYNC_COMPLETION_WAIT_BEGIN_V1739 focus=300")

        monitor = xbmc.Monitor()
        while not self._confirm_event.wait(0.10):
            if monitor.abortRequested() or self._closed:
                break
        return bool(self._confirmed)

    def _confirm_completion_v1739(self, source="", action_id=None):
        """Confirm the completed initial sync from click, keyboard, or remote OK.

        Some Kodi/Windows combinations deliver Enter/OK to WindowXMLDialog as
        onAction(ACTION_SELECT_ITEM) without calling onClick() for the focused
        transparent button.  Treat every select/enter action as the one visible
        completion button while completion mode is active.
        """
        if not self._completed:
            return False
        self._confirmed = True
        try:
            self._confirm_event.set()
        except Exception:
            pass
        try:
            focus_id = self.getFocusId()
        except Exception:
            focus_id = -1
        _log("PKM_SYNC_COMPLETION_CONFIRM_V1739 source=%s action=%s focus=%s" % (
            source or "unknown", "" if action_id is None else action_id, focus_id
        ))
        try:
            self.close()
        except Exception:
            pass
        return True

    def onClick(self, controlId):
        if controlId == self.CANCEL_ID:
            if self._completed:
                self._confirm_completion_v1739(source="onclick", action_id=controlId)
                return
            self._canceled = True
            try:
                self.close()
            except Exception:
                pass

    def onAction(self, action):
        aid = action.getId()
        # ACTION_SELECT_ITEM=7, PLAYER_PLAY=79, MOUSE_LEFT_CLICK=100, ENTER=135.
        # In completion mode there is exactly one actionable control, so these
        # are all equivalent to pressing the highlighted 확인 button.
        if self._completed and aid in (7, 79, 100, 135):
            self._confirm_completion_v1739(source="onaction", action_id=aid)
            return
        if aid in (9, 10, 92, 216, 247):
            if self._completed:
                # Completion requires explicit 확인; Back must not expose Home
                # before the initial setup transaction has been acknowledged.
                return
            self._canceled = True
            try:
                self.close()
            except Exception:
                pass

class PKMSyncCompletionDialog(xbmcgui.WindowXMLDialog):
    """Interactive completion dialog owned by the current plugin thread.

    Kodi WindowXMLDialog input callbacks are only reliable when ``doModal()`` is
    invoked by the caller that owns the dialog flow.  The active progress window
    is non-interactive and may run on a helper thread, but this completion window
    is opened only after the progress modal has closed and is always modal on the
    current settings/plugin thread.
    """
    CONFIRM_ID = 300
    PROGRESS_ID = 20

    def __init__(self, *args, **kwargs):
        self.heading = _display_text_for_kodi(kwargs.pop("heading", ADDON_NAME))
        self.message = _display_text_for_kodi(kwargs.pop("message", ""))
        self.confirmed = False
        self._ready = threading.Event()
        super(PKMSyncCompletionDialog, self).__init__(*args, **kwargs)

    def _split_message(self):
        parts = [x for x in _display_text_for_kodi(self.message).split("\n")]
        return (
            parts[0] if len(parts) > 0 else "",
            parts[1] if len(parts) > 1 else "",
            parts[2] if len(parts) > 2 else "",
        )

    def _apply_props(self):
        line1, line2, line3 = self._split_message()
        values = {
            "PlexKM.Sync.Title": self.heading or ADDON_NAME,
            "PlexKM.Sync.Line1": line1,
            "PlexKM.Sync.Line2": line2,
            "PlexKM.Sync.Line3": line3,
            "PlexKM.Sync.Percent": "100",
            "PlexKM.Sync.ActionHint": "확인 후 홈으로 이동",
            "PlexKM.Sync.ButtonLabel": "확인",
            "PlexKM.Sync.Completed": "1",
        }
        try:
            gwin = xbmcgui.Window(10000)
            for key, value in values.items():
                gwin.setProperty(key, _display_text_for_kodi(value))
        except Exception:
            pass
        try:
            for key, value in values.items():
                self.setProperty(key, _display_text_for_kodi(value))
        except Exception:
            pass

    def onInit(self):
        self._apply_props()
        # v1741 root fix: the completion window is a fresh WindowXMLDialog, so
        # its progress control starts at Kodi's default value even though the
        # text property already says 100%.  Set the actual ControlProgress to
        # 100 on this dialog's GUI callback instead of relying on the previous
        # worker-owned progress window state.
        progress_percent = -1
        try:
            progress = self.getControl(self.PROGRESS_ID)
            progress.setPercent(100)
            progress_percent = 100
        except Exception:
            _log("PKM_SYNC_COMPLETION_PROGRESS_SET_FAILED_V1741\n%s" % traceback.format_exc(), xbmc.LOGWARNING)
        try:
            self.setFocusId(self.CONFIRM_ID)
        except Exception:
            pass
        try:
            self._ready.set()
        except Exception:
            pass
        _log(
            "PKM_SYNC_COMPLETION_MODAL_READY_V1741 focus=%s progress_percent=%s owner_thread=%s"
            % (
                self.getFocusId() if hasattr(self, "getFocusId") else -1,
                progress_percent,
                threading.current_thread().name,
            )
        )

    def _confirm(self, source, action_id=None):
        self.confirmed = True
        try:
            focus_id = self.getFocusId()
        except Exception:
            focus_id = -1
        _log(
            "PKM_SYNC_COMPLETION_CONFIRM_V1740 source=%s action=%s focus=%s owner_thread=%s"
            % (
                source or "unknown",
                "" if action_id is None else action_id,
                focus_id,
                threading.current_thread().name,
            )
        )
        try:
            self.close()
        except Exception:
            pass

    def onClick(self, controlId):
        if int(controlId) == self.CONFIRM_ID:
            self._confirm("onclick", controlId)

    def onAction(self, action):
        aid = action.getId()
        # Standard Kodi select/enter actions.  Mouse activation is normally
        # delivered through onClick(), but action 100 is accepted as well.
        if aid in (7, 79, 100, 135):
            self._confirm("onaction", aid)
            return
        if aid in (9, 10, 92, 216, 247):
            # Initial setup completion is transactional; acknowledge it with the
            # single visible button rather than dismissing the final state.
            return

    def show_modal_v1740(self):
        _log(
            "PKM_SYNC_COMPLETION_MODAL_BEGIN_V1740 owner_thread=%s helper_thread=0"
            % threading.current_thread().name
        )
        self._apply_props()
        self.doModal()
        _log(
            "PKM_SYNC_COMPLETION_MODAL_END_V1740 confirmed=%d owner_thread=%s"
            % (1 if self.confirmed else 0, threading.current_thread().name)
        )
        return bool(self.confirmed)


def create_pkm_sync_completion(heading, message=""):
    return PKMSyncCompletionDialog(
        "plexkm_sync_progress.xml",
        ADDON.getAddonInfo("path"),
        "Default",
        "1080i",
        heading=heading or ADDON_NAME,
        message=message or "",
    )



def create_pkm_sync_progress():
    # v1841 Android stability: do not run a custom WindowXMLDialog on a helper
    # daemon thread.  Android's Kodi GUI/native window objects must stay on the
    # caller-owned dialog path; the native progress dialog provides that path
    # without sharing one WindowXML instance between the sync and modal threads.
    try:
        if xbmc.getCondVisibility("System.Platform.Android"):
            _log("PKM_SYNC_PROGRESS_NATIVE_ANDROID_V1841 helper_windowxml_thread=0", xbmc.LOGINFO)
            return xbmcgui.DialogProgress()
    except Exception:
        pass
    try:
        return PKMSyncProgressDialog(
            "plexkm_sync_progress.xml",
            ADDON.getAddonInfo("path"),
            "Default",
            "1080i",
            heading=ADDON_NAME,
        )
    except Exception:
        _log("PKM_SYNC_PROGRESS_CREATE_FAILED fallback_to_kodi_dialog\n%s" % traceback.format_exc(), xbmc.LOGWARNING)
        return xbmcgui.DialogProgress()


def progress_create(progress, heading, message=""):
    heading = _display_text_for_kodi(heading)
    message = _display_text_for_kodi(message)
    try:
        progress.create(heading, message)
    except TypeError:
        progress.create(heading)
        try:
            if message:
                progress.update(0, message)
        except Exception:
            pass


def progress_update(progress, percent, message=""):
    if progress is None:
        return
    message = _display_text_for_kodi(message)
    try:
        progress.update(int(percent), message)
    except TypeError:
        try:
            progress.update(int(percent))
        except Exception:
            pass


def progress_complete_and_wait(progress, heading, message=""):
    """Close the worker-owned progress window, then confirm on caller thread.

    v1740 root fix: the old implementation waited for input on the same
    WindowXMLDialog whose ``doModal()`` was running in a daemon thread.  Kodi
    painted that window but did not dispatch its onClick/onAction callbacks.
    The interactive completion screen is now a fresh modal dialog opened
    synchronously on the current settings/plugin thread.
    """
    heading = _display_text_for_kodi(heading or ADDON_NAME)
    message = _display_text_for_kodi(message or "")

    try:
        if progress is not None:
            close_wait = getattr(progress, "close_and_wait_v1740", None)
            if callable(close_wait):
                if not close_wait(timeout=2.5):
                    _log("PKM_SYNC_PROGRESS_CLOSE_TIMEOUT_V1740", xbmc.LOGWARNING)
            else:
                try:
                    progress.close()
                except Exception:
                    pass
                try:
                    xbmc.sleep(80)
                except Exception:
                    pass

        dialog = create_pkm_sync_completion(heading, message)
        return bool(dialog.show_modal_v1740())
    except Exception:
        _log("PKM_SYNC_COMPLETION_MODAL_FAILED_V1740\n%s" % traceback.format_exc(), xbmc.LOGWARNING)
        try:
            xbmcgui.Dialog().ok(heading, message)
            return True
        except Exception:
            return False
