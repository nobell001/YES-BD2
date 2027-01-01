import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.utils import game_sound


class FakeVolume:
    def __init__(self, muted=False, output="speakers"):
        self.muted = muted
        self.output = output
        self.calls = []

    def GetMute(self):
        return 1 if self.muted else 0

    def SetMute(self, mute, _context):
        self.calls.append(mute)
        self.muted = bool(mute)


class FakeMixer:
    def __init__(self):
        self.games = {}
        self.reads = 0

    def volumes(self, pid):
        self.reads += 1
        return [(volume.output, volume) for volume in self.games.get(pid, [])]


class GameSoundTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "game_sound.json"
        self.mixer = FakeMixer()
        for patch in (
            mock.patch.object(game_sound, "SETTINGS_FILE", self.file),
            mock.patch.object(game_sound, "mixer", self.mixer),
            mock.patch.object(game_sound, "_session_key", lambda: "1"),
            mock.patch.dict(game_sound._held, {"pid": 0, "outputs": []}),
            mock.patch.dict(game_sound._retry, {"pid": 0, "at": 0.0}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        # In-memory state of the tool; restart_tool() wipes it like a new start.
        self.restart_tool()
        self.addCleanup(self.restart_tool)
        self.started = {}  # pid -> time.time() the game process started
        self.alive = set()  # pids of game processes with no sound session
        for name, fake in (
            ("_process_started", lambda pid: self.started.get(pid)),
            ("_process_exists", lambda pid: pid in self.mixer.games or pid in self.alive),
        ):
            if hasattr(game_sound, name):
                patch = mock.patch.object(game_sound, name, fake)
                patch.start()
                self.addCleanup(patch.stop)

    @staticmethod
    def restart_tool():
        game_sound._held.update(pid=0, outputs=[])
        game_sound._retry.update(pid=0, at=0.0)
        game_sound._owed_check.update(pid=0, at=0.0)
        game_sound._closing.clear()

    def start_a_run_before(self):
        """The left-over check was already done by an earlier run."""
        saved = self.saved() if self.file.exists() else {}
        saved[game_sound.CHECKED_KEY] = ["speakers", "headset"]
        self.file.write_text(json.dumps(saved), encoding="utf-8")

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def test_off_by_default_and_saved(self):
        self.assertFalse(game_sound.enabled())
        game_sound.set_enabled(True)
        self.assertTrue(game_sound.enabled())
        self.assertTrue(self.saved()[game_sound.MUTE_KEY])

    def test_setting_off_never_mutes(self):
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        self.assertEqual(volume.calls, [])
        self.assertEqual(self.mixer.reads, 0)

    def test_mutes_while_running_and_gives_the_sound_back(self):
        game_sound.set_enabled(True)
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        self.assertTrue(volume.muted)
        self.assertTrue(game_sound.holding())
        marks = self.saved()[game_sound.MUTED_KEY]
        self.assertEqual(marks, {"1": {"pid": 100, "was_muted": False, "outputs": ["speakers"]}})
        game_sound.follow(True, 100, now=1)
        self.assertEqual(volume.calls, [1])  # not set again every second
        game_sound.follow(False, 100, now=2)
        self.assertFalse(volume.muted)
        self.assertFalse(game_sound.holding())
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {})

    def test_a_game_muted_before_the_run_stays_muted(self):
        game_sound.set_enabled(True)
        self.start_a_run_before()
        volume = FakeVolume(muted=True)
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        game_sound.follow(False, 100, now=1)
        self.assertTrue(volume.muted)

    def test_turning_the_setting_off_mid_run_gives_the_sound_back(self):
        game_sound.set_enabled(True)
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        game_sound.set_enabled(False)
        game_sound.follow(True, 100, now=1)
        self.assertFalse(volume.muted)

    def test_a_reopened_game_is_muted_too(self):
        game_sound.set_enabled(True)
        old, new = FakeVolume(), FakeVolume()
        self.mixer.games[100] = [old]
        game_sound.follow(True, 100, now=0)
        del self.mixer.games[100]  # the game closed
        self.mixer.games[200] = [new]
        game_sound.follow(True, 200, now=1)
        self.assertTrue(new.muted)
        self.assertEqual(game_sound._held["pid"], 200)

    def test_a_game_closed_mid_run_gets_its_sound_back_when_reopened(self):
        # Live 2026-10-10: Windows kept the mute for the next start; the run
        # after the restart read "was muted" and never gave the sound back.
        game_sound.set_enabled(True)
        old, new = FakeVolume(), FakeVolume(muted=True)
        self.mixer.games[100] = [old]
        game_sound.follow(True, 100, now=0)
        del self.mixer.games[100]  # 闪退
        game_sound.follow(False, 0, now=1)
        self.mixer.games[200] = [new]
        game_sound.follow(True, 200, now=2)
        self.assertTrue(new.muted)
        game_sound.follow(False, 200, now=3)
        self.assertFalse(new.muted)
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {})

    def test_a_game_reopened_after_the_run_gets_its_sound_back(self):
        game_sound.set_enabled(True)
        old, new = FakeVolume(), FakeVolume(muted=True)
        self.mixer.games[100] = [old]
        game_sound.follow(True, 100, now=0)
        del self.mixer.games[100]
        game_sound.follow(False, 0, now=1)
        self.assertIn(game_sound.OWED_KEY, self.saved())  # kept until then
        game_sound.follow(False, 200, now=2)  # opened, no sound yet
        self.mixer.games[200] = [new]
        game_sound.follow(False, 200, now=2.5)
        self.assertTrue(new.muted)  # waits RETRY_SECONDS
        game_sound.follow(False, 200, now=2 + game_sound.RETRY_SECONDS + 0.1)
        self.assertFalse(new.muted)
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {})
        new.muted = True  # the player mutes it afterwards: left alone
        game_sound.follow(False, 200, now=20)
        self.assertTrue(new.muted)

    def test_left_over_mute_of_a_closed_game_is_undone_when_it_opens(self):
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"1": {"pid": 100, "was_muted": False}}}),
            encoding="utf-8",
        )
        game_sound.restore_left_over()
        self.assertIn(game_sound.OWED_KEY, self.saved())
        volume = FakeVolume(muted=True)
        self.mixer.games[300] = [volume]
        game_sound.follow(False, 300, now=0)
        self.assertFalse(volume.muted)

    # 2026-12-08 player (简中): 「设置过跑的时候静音以后，游戏不管开没开yesbd2都没有声音了」.

    def test_tool_closed_after_the_muted_game_closed_still_gives_the_sound_back(self):
        # 做完关闭游戏 closes the game while muted, then the player closes the
        # tool: the owed unmute used to be wiped on quit, and every later run
        # read the remembered mute as "muted by the player" and kept it.
        game_sound.set_enabled(True)
        self.mixer.games[100] = [FakeVolume()]
        game_sound.follow(True, 100, now=0)
        del self.mixer.games[100]  # the game closed, still muted
        game_sound.follow(True, 0, now=1)
        game_sound.follow(False, 0, now=2)
        game_sound.restore()  # the tool closes (aboutToQuit)
        self.restart_tool()
        game_sound.restore_left_over()  # the tool opens again
        new = FakeVolume(muted=True)  # Windows remembered the mute
        self.mixer.games[200] = [new]
        game_sound.follow(False, 200, now=10)
        self.assertFalse(new.muted)

    def test_next_run_after_the_tool_was_closed_gives_the_sound_back(self):
        game_sound.set_enabled(True)
        self.mixer.games[100] = [FakeVolume()]
        game_sound.follow(True, 100, now=0)
        del self.mixer.games[100]
        game_sound.follow(True, 0, now=1)
        game_sound.restore()
        self.restart_tool()
        game_sound.restore_left_over()
        new = FakeVolume(muted=True)
        self.mixer.games[200] = [new]
        game_sound.follow(True, 200, now=10)  # the next run starts at once
        self.assertTrue(new.muted)
        game_sound.follow(False, 200, now=11)
        self.assertFalse(new.muted)

    def test_quitting_with_nothing_held_keeps_the_owed_unmute(self):
        self.file.write_text(
            json.dumps({game_sound.OWED_KEY: {"pid": 100, "since": 5.0}}), encoding="utf-8"
        )
        game_sound.restore()
        self.assertIn(game_sound.OWED_KEY, self.saved())

    def test_the_tool_gives_the_sound_back_before_closing_the_game(self):
        game_sound.set_enabled(True)
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        game_sound.before_close({100})
        self.assertFalse(volume.muted)
        self.assertFalse(game_sound.holding())
        game_sound.follow(True, 100, now=1)  # still closing: not muted again
        self.assertFalse(volume.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {})
        new = FakeVolume()
        self.mixer.games[200] = [new]  # reopened (自动登录 restart): muted again
        game_sound.follow(True, 200, now=2)
        self.assertTrue(new.muted)

    def test_owed_unmute_is_not_given_to_a_game_opened_before(self):
        # The player's own game, opened before the muted one closed, was not
        # given the remembered mute; leave it as it is.
        self.file.write_text(
            json.dumps({game_sound.OWED_KEY: {"pid": 100, "since": 1000.0}}), encoding="utf-8"
        )
        older = FakeVolume(muted=True)
        self.mixer.games[300] = [older]
        self.started[300] = 500.0
        game_sound.follow(False, 300, now=0)
        self.assertTrue(older.muted)
        self.assertIn(game_sound.OWED_KEY, self.saved())
        newer = FakeVolume(muted=True)
        self.mixer.games[400] = [newer]
        self.started[400] = 1200.0
        game_sound.follow(False, 400, now=10)
        self.assertFalse(newer.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())

    def test_a_clone_that_logged_off_mid_run_owes_the_desktop_game(self):
        # 桌面分身 and the desktop share the game's remembered mute.
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"2": {"pid": 900, "was_muted": False}}}),
            encoding="utf-8",
        )
        game_sound.restore_left_over()
        volume = FakeVolume(muted=True)
        self.mixer.games[300] = [volume]
        game_sound.follow(False, 300, now=0)
        self.assertFalse(volume.muted)
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {})

    def test_a_clone_still_running_is_left_alone(self):
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"2": {"pid": 900, "was_muted": False}}}),
            encoding="utf-8",
        )
        self.alive.add(900)
        volume = FakeVolume(muted=True)
        self.mixer.games[300] = [volume]
        game_sound.follow(False, 300, now=0)
        self.assertTrue(volume.muted)
        self.assertIn("2", self.saved()[game_sound.MUTED_KEY])

    def test_a_game_left_muted_by_an_older_version_gets_its_sound_back_once(self):
        # Leo 2026-12-08: players already stuck muted get it back once; after
        # that a game the player muted stays muted.
        game_sound.set_enabled(True)
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(True, 100, now=0)
        game_sound.follow(False, 100, now=1)
        self.assertFalse(stuck.muted)
        stuck.muted = True  # the player mutes it on purpose
        game_sound.follow(True, 100, now=2)
        game_sound.follow(False, 100, now=3)
        self.assertTrue(stuck.muted)

    def test_turning_the_setting_off_gives_a_stuck_game_its_sound_back(self):
        # 2026-12-17: 开关「跑的时候静音」、重下、重开游戏都还是没声音。Windows
        # remembers the mute, the tool has no record of it: turning the
        # setting off must still give the sound back.
        self.start_a_run_before()
        game_sound.set_enabled(True)
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(False, 100, now=0)
        self.assertTrue(stuck.muted)  # no record: left alone
        game_sound.set_enabled(False)
        game_sound.follow(False, 100, now=1)
        self.assertFalse(stuck.muted)
        stuck.muted = True  # the player mutes it on purpose afterwards
        game_sound.follow(False, 100, now=2)
        self.assertTrue(stuck.muted)  # once only

    def test_setting_turned_off_with_the_game_closed_waits_for_it(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        game_sound.set_enabled(False)
        game_sound.follow(False, 0, now=0)
        game_sound.follow(False, 100, now=1)  # opened, no sound yet
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(False, 100, now=2)
        self.assertTrue(stuck.muted)  # waits RETRY_SECONDS
        game_sound.follow(False, 100, now=1 + game_sound.RETRY_SECONDS + 0.1)
        self.assertFalse(stuck.muted)

    def test_setting_turned_off_is_kept_when_the_tool_closes_first(self):
        # Turned off with the game closed, tool closed, both opened later.
        self.start_a_run_before()
        game_sound.set_enabled(True)
        game_sound.set_enabled(False)
        game_sound.restore()
        self.restart_tool()
        game_sound.restore_left_over()
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(False, 100, now=0)
        self.assertFalse(stuck.muted)

    def test_an_unmute_windows_refused_stays_owed(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)

        def refuse(_mute, _context):
            raise OSError("device invalidated")

        with mock.patch.object(volume, "SetMute", refuse):
            game_sound.follow(False, 100, now=1)
            self.assertTrue(volume.muted)
        self.assertIn(game_sound.OWED_KEY, self.saved())
        game_sound.follow(False, 100, now=2)
        self.assertTrue(volume.muted)  # waits LOOK_AGAIN_SECONDS
        game_sound.follow(False, 100, now=1 + game_sound.LOOK_AGAIN_SECONDS + 0.1)
        self.assertFalse(volume.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())

    # 2026-12-22, measured on 2K: Windows remembers a mute per output device.

    def test_the_output_changed_mid_run_is_unmuted_when_used_again(self):
        # Muted on the headset; the headset is unplugged mid-run and the game
        # goes on (not muted) on the speakers.  The run's end used to unmute
        # the speakers and forget: silent for good on the headset, whatever
        # the player reinstalls or restarts.
        self.start_a_run_before()
        game_sound.set_enabled(True)
        self.mixer.games[100] = [FakeVolume(output="headset")]
        game_sound.follow(True, 100, now=0)
        speakers = FakeVolume(output="speakers")
        self.mixer.games[100] = [speakers]
        game_sound.follow(False, 100, now=60)
        self.assertEqual(list(self.saved()[game_sound.OWED_KEY]), ["headset"])
        # Closed, opened again on the headset with the remembered mute.
        headset = FakeVolume(muted=True, output="headset")
        self.mixer.games = {200: [headset]}
        self.restart_tool()
        game_sound.restore_left_over()
        game_sound.follow(False, 200, now=5)
        self.assertFalse(headset.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())
        self.assertEqual(speakers.calls, [])

    def test_the_output_used_again_in_the_same_game_is_unmuted_too(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        self.mixer.games[100] = [FakeVolume(output="headset")]
        game_sound.follow(True, 100, now=0)
        self.mixer.games[100] = [FakeVolume(output="speakers")]
        game_sound.follow(False, 100, now=60)
        headset = FakeVolume(muted=True, output="headset")
        self.mixer.games[100].append(headset)
        game_sound.follow(False, 100, now=60 + game_sound.LOOK_AGAIN_SECONDS + 0.1)
        self.assertFalse(headset.muted)

    def test_every_output_muted_by_the_run_is_given_back(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        headset, speakers = FakeVolume(output="headset"), FakeVolume(output="speakers")
        self.mixer.games[100] = [headset, speakers]
        game_sound.follow(True, 100, now=0)
        self.assertTrue(headset.muted and speakers.muted)
        game_sound.follow(False, 100, now=1)
        self.assertFalse(headset.muted or speakers.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())

    def test_only_the_output_the_player_muted_stays_muted(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        headset, speakers = FakeVolume(muted=True, output="headset"), FakeVolume(output="speakers")
        self.mixer.games[100] = [headset, speakers]
        game_sound.follow(True, 100, now=0)
        game_sound.follow(False, 100, now=1)
        self.assertTrue(headset.muted)
        self.assertEqual(headset.calls, [])
        self.assertFalse(speakers.muted)

    def test_a_mute_owed_in_the_clone_is_not_used_up_by_the_desktop_game(self):
        # 桌面分身 has its own output; the desktop's game must not take it.
        self.file.write_text(
            json.dumps(
                {game_sound.MUTED_KEY: {"2": {"pid": 900, "was_muted": False, "outputs": ["remote"]}}}
            ),
            encoding="utf-8",
        )
        desktop = FakeVolume(output="speakers")
        self.mixer.games[300] = [desktop]
        game_sound.follow(False, 300, now=0)
        self.assertEqual(desktop.calls, [])
        self.assertEqual(list(self.saved()[game_sound.OWED_KEY]), ["remote"])
        clone = FakeVolume(muted=True, output="remote")
        self.mixer.games[400] = [clone]
        game_sound.follow(False, 400, now=10)
        self.assertFalse(clone.muted)

    def test_a_run_keeps_what_is_owed_on_another_output(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        saved = self.saved()
        saved[game_sound.OWED_KEY] = {"headset": {"pid": 50, "since": 0.0}}
        self.file.write_text(json.dumps(saved), encoding="utf-8")
        self.mixer.games[100] = [FakeVolume(output="speakers")]
        game_sound.follow(True, 100, now=0)
        game_sound.follow(False, 100, now=1)
        self.assertEqual(list(self.saved()[game_sound.OWED_KEY]), ["headset"])

    def test_outputs_that_never_come_back_do_not_pile_up(self):
        # 桌面分身 may get a new output id each time.
        self.start_a_run_before()
        game_sound.set_enabled(True)
        for number in range(game_sound.MAX_OUTPUTS + 5):
            self.mixer.games = {number + 1: [FakeVolume(output=f"remote{number}")]}
            game_sound.follow(True, number + 1, now=number * 10)
            self.mixer.games.clear()
            game_sound.follow(True, 0, now=number * 10 + 1)
        saved = self.saved()
        for key in (game_sound.OWED_KEY, game_sound.CHECKED_KEY):
            self.assertEqual(len(saved[key]), game_sound.MAX_OUTPUTS)
            self.assertIn(f"remote{game_sound.MAX_OUTPUTS + 4}", saved[key])

    def test_the_clones_output_is_the_same_one_each_time_it_opens(self):
        # 2K 2026-12-22: 「遠端音訊」 got ...04, then ...05; the owed unmute of
        # a clone closed mid-run was never found again.
        guid = "{12345678-1111-2222-3333-0000C5261E45}"
        first, second = (game_sound._output_key("{3.0.0.0000000%d}.%s" % (n, guid)) for n in (4, 5))
        self.assertEqual(first, second)
        self.assertEqual(game_sound._output_key("{0.0.0.00000000}.{a}"), "{a}")
        self.assertEqual(game_sound._output_key("headset"), "headset")

    def test_the_log_tells_the_outputs_apart(self):
        self.assertEqual(
            game_sound._names(["{6d1f2a30-1111-2222-3333-0123456789ab}", ""]), "456789ab, any"
        )
        self.assertEqual(game_sound._names([]), "none")

    def test_setting_turned_off_gives_back_every_output_once(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        game_sound.set_enabled(False)
        speakers = FakeVolume(muted=True, output="speakers")
        self.mixer.games[100] = [speakers]
        game_sound.follow(False, 100, now=0)
        self.assertFalse(speakers.muted)
        headset = FakeVolume(muted=True, output="headset")
        self.mixer.games[100] = [headset]
        game_sound.follow(False, 100, now=game_sound.LOOK_AGAIN_SECONDS + 0.1)
        self.assertFalse(headset.muted)
        headset.muted = True  # the player's own mute
        game_sound.follow(False, 100, now=3 * game_sound.LOOK_AGAIN_SECONDS)
        self.assertTrue(headset.muted)

    def test_setting_turned_off_and_on_again_still_gives_the_sound_back(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        game_sound.set_enabled(False)
        game_sound.set_enabled(True)
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(True, 100, now=0)  # a run starts right away
        game_sound.follow(False, 100, now=1)
        self.assertFalse(stuck.muted)

    def test_windows_own_system_sounds_are_never_touched(self):
        system = FakeVolume(muted=True)  # Windows lists them as process 0
        self.mixer.games[0] = [system]
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"1": {"pid": 0, "was_muted": False}}}), encoding="utf-8"
        )
        game_sound.restore_left_over()
        self.assertEqual(system.calls, [])

    def test_a_busy_settings_file_does_not_wipe_the_saved_state(self):
        # 桌面分身's tool or an antivirus scan holds the file for a moment.
        self.start_a_run_before()
        game_sound.set_enabled(True)
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=0)
        self.mixer.games.clear()  # closed while muted
        real_open, busy = open, [2]

        def busy_open(file, mode="r", *args, **kwargs):
            if str(file) == str(self.file) and "r" in mode and busy[0]:
                busy[0] -= 1
                raise PermissionError(13, "in use")
            return real_open(file, mode, *args, **kwargs)

        with mock.patch("builtins.open", busy_open):
            game_sound.restore()
        self.assertEqual(busy[0], 0)
        self.assertTrue(game_sound.enabled())
        self.assertIn(game_sound.OWED_KEY, self.saved())

    def test_setting_turned_off_mid_run_unmutes_a_game_muted_before(self):
        self.start_a_run_before()
        game_sound.set_enabled(True)
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(True, 100, now=0)  # taken as the player's own mute
        game_sound.set_enabled(False)
        game_sound.follow(True, 100, now=1)
        self.assertFalse(stuck.muted)
        self.assertFalse(game_sound.holding())

    def test_setting_turned_off_clears_an_owed_unmute(self):
        self.start_a_run_before()
        saved = self.saved()
        saved[game_sound.OWED_KEY] = {"pid": 50, "since": 0.0}
        self.file.write_text(json.dumps(saved), encoding="utf-8")
        game_sound.set_enabled(False)
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.follow(False, 100, now=0)
        self.assertFalse(stuck.muted)
        self.assertNotIn(game_sound.OWED_KEY, self.saved())

    def test_turning_the_setting_on_leaves_a_muted_game_alone(self):
        self.start_a_run_before()
        stuck = FakeVolume(muted=True)
        self.mixer.games[100] = [stuck]
        game_sound.set_enabled(True)
        game_sound.follow(False, 100, now=0)
        self.assertTrue(stuck.muted)
        self.assertEqual(stuck.calls, [])

    def test_a_game_without_sound_yet_is_tried_again_later(self):
        game_sound.set_enabled(True)
        game_sound.follow(True, 100, now=0)
        self.assertFalse(game_sound.holding())
        game_sound.follow(True, 100, now=1)
        self.assertEqual(self.mixer.reads, 1)  # waits RETRY_SECONDS
        volume = FakeVolume()
        self.mixer.games[100] = [volume]
        game_sound.follow(True, 100, now=game_sound.RETRY_SECONDS + 0.1)
        self.assertTrue(volume.muted)

    def test_every_sound_of_the_game_is_muted(self):
        game_sound.set_enabled(True)
        volumes = [FakeVolume(), FakeVolume()]
        self.mixer.games[100] = volumes
        game_sound.follow(True, 100, now=0)
        self.assertTrue(all(volume.muted for volume in volumes))

    def test_no_game_window_does_nothing(self):
        game_sound.set_enabled(True)
        game_sound.follow(True, 0, now=0)
        self.assertEqual(self.mixer.reads, 0)

    def test_mixer_errors_do_not_break_the_run(self):
        game_sound.set_enabled(True)

        def broken(_pid):
            raise OSError("no audio device")

        with mock.patch.object(self.mixer, "volumes", broken):
            game_sound.follow(True, 100, now=0)
        self.assertFalse(game_sound.holding())

    def test_left_over_mute_is_undone_at_start(self):
        volume = FakeVolume(muted=True)
        self.mixer.games[100] = [volume]
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"1": {"pid": 100, "was_muted": False}, "2": {}}}),
            encoding="utf-8",
        )
        game_sound.restore_left_over()
        self.assertFalse(volume.muted)
        # The mark of the other Windows session (桌面分身) is left alone.
        self.assertEqual(self.saved()[game_sound.MUTED_KEY], {"2": {}})

    def test_left_over_mark_of_a_muted_game_keeps_it_muted(self):
        volume = FakeVolume(muted=True)
        self.mixer.games[100] = [volume]
        self.file.write_text(
            json.dumps({game_sound.MUTED_KEY: {"1": {"pid": 100, "was_muted": True}}}),
            encoding="utf-8",
        )
        game_sound.restore_left_over()
        self.assertTrue(volume.muted)
        self.assertEqual(volume.calls, [])


class MixerTest(unittest.TestCase):
    """The real reader over stand-ins for pycaw's COM objects."""

    def test_reads_every_output_and_skips_a_broken_one(self):
        import sys
        from types import ModuleType, SimpleNamespace

        def session(pid, volume):
            control = SimpleNamespace(GetProcessId=lambda: pid)
            control.QueryInterface = lambda kind: volume if kind == "volume" else control
            return control

        def output(name, sessions):
            def activate(*_args):
                if sessions is None:
                    raise OSError("unplugged")
                listed = SimpleNamespace(GetCount=lambda: len(sessions), GetSession=lambda i: sessions[i])
                manager = SimpleNamespace(GetSessionEnumerator=lambda: listed)
                manager.QueryInterface = lambda _kind: manager
                return manager

            return SimpleNamespace(GetId=lambda: name, Activate=activate)

        outputs = [
            output("headset", [session(7, "other"), session(100, "a")]),
            output("gone", None),
            output("speakers", [session(100, "b"), session(100, "c")]),
        ]
        asked = []

        def endpoints(flow, state):
            asked.append((flow, state))
            return SimpleNamespace(GetCount=lambda: len(outputs), Item=lambda i: outputs[i])

        def module(name, **content):
            made = ModuleType(name)
            made.__dict__.update(content)
            return made

        enumerator = SimpleNamespace(EnumAudioEndpoints=endpoints)
        modules = {
            "comtypes": module("comtypes", CLSCTX_ALL=23),
            "pycaw": module("pycaw"),
            "pycaw.api": module("pycaw.api"),
            "pycaw.api.audioclient": module("pycaw.api.audioclient", ISimpleAudioVolume="volume"),
            "pycaw.api.audiopolicy": module(
                "pycaw.api.audiopolicy",
                IAudioSessionControl2="control",
                IAudioSessionManager2=SimpleNamespace(_iid_="manager"),
            ),
            "pycaw.constants": module(
                "pycaw.constants",
                DEVICE_STATE=SimpleNamespace(ACTIVE=SimpleNamespace(value=1)),
                EDataFlow=SimpleNamespace(eRender=SimpleNamespace(value=0)),
            ),
            "pycaw.utils": module(
                "pycaw.utils", AudioUtilities=SimpleNamespace(GetDeviceEnumerator=lambda: enumerator)
            ),
        }
        with mock.patch.dict(sys.modules, modules):
            found = game_sound._Mixer.volumes(100)
        self.assertEqual(found, [("headset", "a"), ("speakers", "b"), ("speakers", "c")])
        self.assertEqual(asked, [(0, 1)])


class SoundWatchTest(unittest.TestCase):
    """The shell's once-a-second check passes the run state and the game's process."""

    def test_tick_follows_the_running_task(self):
        from types import SimpleNamespace

        from src.ui.shell import data, sound_watch

        batch = object()
        window = SimpleNamespace(hwnd=55, to_handle_mute=True)
        og = SimpleNamespace(device_manager=SimpleNamespace(hwnd_window=window))
        seen = []

        def follow(running, pid):
            seen.append((running, pid))

        with (
            mock.patch.object(data, "current_task", lambda: batch),
            mock.patch.object(data, "onetime_tasks", lambda: [batch]),
            mock.patch.object(data, "og", lambda: og),
            mock.patch.object(game_sound, "pid_of", lambda hwnd: hwnd * 10),
            mock.patch.object(game_sound, "follow", follow),
            mock.patch.object(game_sound, "holding", lambda: True),
        ):
            sound_watch.tick()
        self.assertEqual(seen, [(True, 550)])
        self.assertFalse(window.to_handle_mute)

    def test_a_run_waiting_for_the_login_keeps_the_game_muted(self):
        from types import SimpleNamespace

        from src.ui.shell import data, sound_watch

        batch = SimpleNamespace(_start_after_login=True)
        login = object()
        seen = []
        with (
            mock.patch.object(data, "current_task", lambda: login),
            mock.patch.object(data, "onetime_tasks", lambda: [batch]),
            mock.patch.object(data, "og", lambda: SimpleNamespace()),
            mock.patch.object(game_sound, "follow", lambda running, pid: seen.append(running)),
        ):
            sound_watch.tick()
        self.assertEqual(seen, [True])

    def test_tick_without_a_run_or_game(self):
        from types import SimpleNamespace

        from src.ui.shell import data, sound_watch

        seen = []

        def follow(running, pid):
            seen.append((running, pid))

        with (
            mock.patch.object(data, "current_task", lambda: None),
            mock.patch.object(data, "onetime_tasks", lambda: []),
            mock.patch.object(data, "og", lambda: SimpleNamespace()),
            mock.patch.object(game_sound, "follow", follow),
        ):
            sound_watch.tick()
        self.assertEqual(seen, [(False, 0)])


class SoundButtonTest(unittest.TestCase):
    """Sound / no sound over every start button (Leo 2026-12-28 「能在其他功能上也加上
    靜音功能嗎」; 2026-12-30 「就像windows右下那樣 他不會做兩個開關」)."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(game_sound, "SETTINGS_FILE", Path(folder.name) / "game_sound.json")
        patch.start()
        self.addCleanup(patch.stop)

    def banner(self):
        import shiboken6

        from src.ui.shell.hero import Hero, StartBox

        banner = Hero("page")
        banner.set_start(StartBox("开始", lambda: None))
        # Held until the test ends, then deleted here: a page nobody holds goes
        # at any clean-up of memory, and takes its button along between two presses.
        self.addCleanup(shiboken6.delete, banner)
        return banner

    def game(self, pid=7):
        """An open game with sound; nothing runs."""
        from types import SimpleNamespace

        from src.ui.shell import data

        volume, mixer = FakeVolume(), FakeMixer()
        mixer.games[pid] = [volume]
        window = SimpleNamespace(hwnd=55)
        og = SimpleNamespace(device_manager=SimpleNamespace(hwnd_window=window))
        game_sound._held.update(pid=0, outputs=[])
        self.addCleanup(game_sound._held.update, pid=0, outputs=[])
        for patch in (
            mock.patch.object(game_sound, "mixer", mixer),
            mock.patch.object(game_sound, "pid_of", lambda _hwnd: pid),
            mock.patch.object(data, "current_task", lambda: None),
            mock.patch.object(data, "onetime_tasks", lambda: []),
            mock.patch.object(data, "og", lambda: og),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        return volume

    def test_a_press_mutes_at_once_with_nothing_running(self):
        # Leo 2026-12-30 「我希望點擊就生效」.
        from src.ui.shell import sound_watch

        volume = self.game()
        button = self.banner().start.sound
        button.click()
        self.assertTrue(volume.muted)
        sound_watch.tick()  # and it stays so
        self.assertTrue(volume.muted)
        button.click()
        self.assertFalse(volume.muted)
        self.assertFalse(game_sound.holding())

    def test_a_press_outlasts_the_run_that_ends(self):
        volume = self.game()
        self.banner().start.sound.click()
        game_sound.follow(True, 7)
        game_sound.follow(False, 7)
        self.assertTrue(volume.muted)
        game_sound.restore()  # the tool closes
        self.assertFalse(volume.muted)

    def test_the_setting_alone_still_covers_only_the_runs(self):
        from src.ui.shell import sound_watch

        volume = self.game()
        sound_watch.set_muted(True)  # 设置
        self.assertFalse(volume.muted)
        game_sound.follow(True, 7)
        self.assertTrue(volume.muted)
        game_sound.follow(False, 7)
        self.assertFalse(volume.muted)

    def test_one_switch_for_every_page(self):
        one, other = self.banner(), self.banner()
        self.assertFalse(one.start.sound.isChecked())
        one.start.sound.click()
        self.assertTrue(game_sound.enabled())
        self.assertTrue(other.start.sound.isChecked())
        other.start.sound.click()
        self.assertFalse(game_sound.enabled())
        self.assertFalse(one.start.sound.isChecked())

    def test_sound_and_muted_look_different(self):
        button = self.banner().start.sound
        loud = button.grab().toImage()
        button.click()
        self.assertNotEqual(loud, button.grab().toImage())

    def test_a_change_made_by_another_tool_is_shown(self):
        # The tool in 桌面分身 shares configs/game_sound.json.
        banner = self.banner()
        game_sound.set_enabled(True)
        banner.show()
        self.assertTrue(banner.start.sound.isChecked())
        self.assertTrue(game_sound.enabled())
        banner.close()

    def test_it_is_not_among_the_page_own_chips_and_stays_while_it_runs(self):
        from src.ui.shell.hero import ChipButton

        banner = self.banner()
        own = banner.add_chip(ChipButton("own"))
        self.assertEqual([own], banner.chips.parts())
        banner.start.set_busy(True)
        self.assertFalse(banner.start.sound.isHidden())

    def test_turned_off_mid_run_from_a_page_gives_the_sound_back(self):
        # 2026-12-08 / 12-17: a switch must never leave the game muted for good.
        volume = FakeVolume()
        game_sound._held.update(pid=0, outputs=[])
        self.addCleanup(game_sound._held.update, pid=0, outputs=[])
        mixer = FakeMixer()
        mixer.games[7] = [volume]
        with mock.patch.object(game_sound, "mixer", mixer):
            banner = self.banner()
            banner.start.sound.click()
            game_sound.follow(True, 7, now=1.0)
            self.assertTrue(volume.muted)
            banner.start.sound.click()
            game_sound.follow(True, 7, now=2.0)
            self.assertFalse(volume.muted)
            self.assertFalse(game_sound.holding())

    def test_the_watch_covers_every_task_not_only_the_daily(self):
        from types import SimpleNamespace

        from src.config import config
        from src.ui.shell import data, sound_watch

        for _module, name in config["onetime_tasks"]:
            task = SimpleNamespace(name=name)
            seen = []
            with (
                self.subTest(task=name),
                mock.patch.object(data, "current_task", lambda task=task: task),
                mock.patch.object(data, "onetime_tasks", lambda task=task: [task]),
                mock.patch.object(data, "og", lambda: SimpleNamespace()),
                mock.patch.object(game_sound, "follow", lambda running, pid, seen=seen: seen.append(running)),
            ):
                sound_watch.tick()
                self.assertEqual([True], seen)


if __name__ == "__main__":
    unittest.main()
