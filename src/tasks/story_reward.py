"""The first-watch 「REWARD」 banner after a story: 亲密度's 故事 and the 活动's
剧情 show the same one over the list the story was opened from.  Its words and
places are in affinity/story.py (4K clone 繁中 2026-12-04)."""

from __future__ import annotations

from src.tasks.affinity import story
from src.utils.press_confirm import wait_for


class StoryRewardMixin:
    """Needs a ClaimPageMixin host; ``story_label`` starts its log lines."""

    story_label = ""

    def _poll(self, check, seconds: float) -> bool:
        return bool(wait_for(check, seconds, sleep=self.sleep, poll=0.3))

    def _close_story_reward(self, frame=None) -> bool:
        """The first-watch 「REWARD」 banner over the 故事 popup (钻石 80, 4K
        clone 2026-12-04): Esc closes it (live), a tap on its line when Esc
        did nothing.  True when one was up."""
        frame = self.capture_frame() if frame is None else frame
        line = self._story_reward(frame)
        if line is None:
            return False
        self._save_reward_picture(frame)
        self.log_info(f"{self.story_label}：关闭看故事的奖励弹窗。")
        self.tap_escape(after_sleep=1.0)
        if self._poll(lambda: self._story_reward(self.capture_frame()) is None, 2.0):
            return True
        word = self._box_with(line, story.REWARD_LINE_WORDS)
        point = story.REWARD_LINE_POINT
        if word is not None:
            point = (round(word.x + word.width / 2), round(word.y + word.height / 2))
        self._click_reference(*point, after_sleep=1.0)  # 不用确认：调用处循环，还在下一轮再关
        return True

    def _story_reward(self, frame) -> list | None:
        """The reward banner's bottom-line boxes when it is up, else None."""
        if frame is None:
            return None
        title = self._reference_boxes(frame, story.REWARD_ROI, "故事奖励")
        line = self._reference_boxes(frame, story.REWARD_LINE_ROI, "故事奖励说明")
        if not story.is_reward(self._boxes_text(title), self._boxes_text(line)):
            return None
        return line
