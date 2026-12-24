from __future__ import annotations

import re
from difflib import SequenceMatcher

import numpy as np

from src.utils.mouse_guard import clock as monotonic  # 等鼠标、等游戏出画面的时间不算
from src.tasks.map_trade.data import (
    SHOP_CARTRIDGE_BRIGHTNESS,
    SHOP_CARTRIDGE_PAGE_INDEX,
    SHOP_CARTRIDGE_PAGES,
    SHOP_CARTRIDGE_ROW_INDEX,
    SHOP_FAVORITE_POINTS,
    SHOP_PURCHASE_REFERENCES,
    SHOP_CHARACTER_EVENT_IDS,
    ShopCartridgePage,
    shop_purchase_reference,
)
from src.tasks.map_trade.models import (
    MatchResult,
    TemplateSpec,
)
from src.tasks.map_trade.trader_constants import (
    SHOP_CARTRIDGE_CANDIDATE_SCORE,
    SHOP_CARTRIDGE_BARE_CATEGORY_PATTERN,
    SHOP_CARTRIDGE_CATEGORY_PATTERN,
    SHOP_CARTRIDGE_CATEGORY_PREFIX,
    SHOP_CARTRIDGE_CONFIRM_SCORE,
    SHOP_CARTRIDGE_MIN_MARGIN,
    SHOP_CARTRIDGE_NAME_MIN_SIMILARITY,
    SHOP_CARTRIDGE_OCR_MIN_CONFIDENCE,
    SHOP_CARTRIDGE_OCR_RELATIVE_ROI,
    SHOP_CARTRIDGE_OCR_ROW_LINK_RADIUS,
    SHOP_CARTRIDGE_RECOGNITION_REGION,
    SHOP_CARTRIDGE_ROW_CLUSTER_RADIUS,
    SHOP_CARTRIDGE_SCALE_RATIOS,
    SHOP_CARTRIDGE_SCROLL_POINT,
    SHOP_DOWN_SCROLL_INTERVAL,
    SHOP_FIRST_PAGE_MAX_UP_SCROLLS,
    SHOP_LIST_TOP_EXTRA_UP_SCROLLS,
    SHOP_UP_SCROLL_RECOGNITION_INTERVAL,
    STAR_ADD_TOAST_KEYWORD,
    STAR_PIXEL_THRESHOLD,
    STAR_POST_CLICK_DELAY,
    STAR_REMOVE_TOAST_KEYWORD,
    STAR_ROI_HALF_SIZE_X,
    STAR_ROI_HALF_SIZE_Y,
    STAR_TEMPLATE_FILE,
    STAR_TEMPLATE_THRESHOLD,
    STAR_VERIFY_ATTEMPTS,
    STAR_VERIFY_INTERVAL,
    ShopCartridgeDetection,
    ShopCartridgeOcrRow,
    ShopCartridgeOcrText,
    ShopCartridgeTemplateCandidate,
)
from src.tasks.map_trade.vision import normalize_text
from src.utils.calibration import FHD_1080
from src.utils import game_language

# 点击商店卡带后等待其变为选中态的窗口与轮询间隔。
SHOP_CARTRIDGE_SELECT_CONFIRM_TIMEOUT = 4.0
SHOP_CARTRIDGE_SELECT_POLL_INTERVAL = 0.25
# A page check's full cartridge scan is reused by the click right after it.
SHOP_SCAN_REUSE_SECONDS = 1.5
# The selected-state check matches only the clicked template, at that spot.
SHOP_SAME_SPOT_TOLERANCE = 8
SHOP_SAME_SPOT_SCORE_DROP = 0.05
# The 繁中 label (故事遊戲卡帶 1) is wide enough that OCR reads the number as a
# box of its own on some rows (clone 2026-10-23: 剧情游戏卡带 | 1, 剧情游戏卡带 | 8);
# a lone number this close on the label's line is joined back (1080 reference).
SHOP_ROW_NUMBER_MAX_DY = 12
SHOP_ROW_NUMBER_MAX_DX = 200
# The cartridge's picture alone, cut out of the 简中 crop of the same shop.
SHOP_CARTRIDGE_ART_SUFFIX = "_art.png"


def shop_cartridge_templates_for_client(reference) -> tuple[str, ...]:
    """Only the crop of the client 主页 was last read in (Leo 10-24: the
    player's language is set; never both).  Every task starts from 主页, so
    the client is known by the time a shop is open."""
    templates = reference.match_templates or reference.cartridge_templates[:1]
    if game_language.client_is_english():
        # The crops above end with the Chinese chapter name; the picture on
        # the cartridge is the same in every client, the OCR row says the rest.
        return (templates[0].removesuffix(".png") + SHOP_CARTRIDGE_ART_SUFFIX,)
    if game_language.client_is_traditional() and len(templates) > 1:
        return templates[1:2]
    return templates[:1]


def join_split_row_numbers(
    texts: list[ShopCartridgeOcrText], scale_x: float, scale_y: float
) -> list[ShopCartridgeOcrText]:
    """A category label without its number, joined with the number box to its right."""
    used: set[int] = set()
    joined: list[ShopCartridgeOcrText] = []
    for index, value in enumerate(texts):
        text = normalize_text(value.text)
        if SHOP_CARTRIDGE_CATEGORY_PATTERN.search(text):
            continue
        if not SHOP_CARTRIDGE_BARE_CATEGORY_PATTERN.search(text):
            continue
        numbers = [
            (other_index, other)
            for other_index, other in enumerate(texts)
            if other_index not in used
            and re.fullmatch(r"\d+", normalize_text(other.text))
            and abs(other.center[1] - value.center[1]) <= SHOP_ROW_NUMBER_MAX_DY * scale_y
            and 0 < other.center[0] - value.center[0] <= SHOP_ROW_NUMBER_MAX_DX * scale_x
        ]
        if not numbers:
            continue
        number_index, number = min(numbers, key=lambda item: item[1].center[0])
        used.update((index, number_index))
        joined.append(
            ShopCartridgeOcrText(
                text=f"{value.text}{number.text}",
                # A lone digit reads with low confidence; the cartridge
                # template still has to agree with the number.
                confidence=value.confidence,
                center=value.center,
            )
        )
    return [value for index, value in enumerate(texts) if index not in used] + joined


class ShopCartridgeNavigationMixin:
    def rebuild_favorites(self) -> bool:
        if not self._reset_shop_to_first_page():
            return False

        for page in SHOP_CARTRIDGE_PAGES:
            if page.scroll_down_from_previous:
                self._scroll_shop_cartridges(
                    scroll_amount=-1,
                    count=page.scroll_down_from_previous,
                    interval=SHOP_DOWN_SCROLL_INTERVAL,
                    after_sleep=0.5,
                )
            if not self._show_shop_page(page):
                labels = "、".join(
                    SHOP_PURCHASE_REFERENCES[value].label
                    for value in page.confirmation_shop_ids
                )
                self.task.log_warning(
                    f"买：向下滚动后未确认第{page.page_number}页边界卡带：{labels}。"
                )
                return False

            for shop_id in page.shop_ids:
                reference = SHOP_PURCHASE_REFERENCES[shop_id]
                if self.progress.favorite_card_complete(shop_id):
                    self.task.log_info(f"买：{reference.label}已有本次完成记录，跳过。")
                    continue
                if not self._select_purchase_cartridge(shop_id):
                    self.task.log_warning(f"买：未能选择{reference.label}。")
                    return False
                if not self._align_unfavorited_points(shop_id):
                    self.task.log_warning(f"买：{reference.label}空收藏位置核对失败。")
                    return False
                self.progress.mark_favorite_card(shop_id)
                self._status("收藏重建进度", f"{reference.label} 已完成")

        self.progress.mark_favorites_built()
        self.task.log_info("买：31张商品卡带的空收藏位置已全部核对完成。")
        return True

    def _show_shop_page(self, page: ShopCartridgePage) -> bool:
        """确认目标页边界卡带；落点偏差时按 OCR 实测顶部行号修正一次再确认。"""
        if self._wait_for_shop_page(page.confirmation_shop_ids):
            return True
        frame = self.vision.capture()
        top_row_index = self._shop_list_top_row_index(frame)
        if top_row_index is None:
            return False
        delta = SHOP_CARTRIDGE_ROW_INDEX[page.shop_ids[0]] - top_row_index
        if delta != 0:
            self.task.log_info(
                f"买：第{page.page_number}页落点偏差，按OCR顶部行号修正{delta:+d}格。"
            )
            self._scroll_shop_cartridges(
                scroll_amount=-1 if delta > 0 else 1,
                count=abs(delta),
                interval=0.0,
                after_sleep=SHOP_UP_SCROLL_RECOGNITION_INTERVAL,
            )
        return self._wait_for_shop_page(page.confirmation_shop_ids)

    def _reset_shop_to_first_page(self) -> bool:
        for attempt in range(SHOP_FIRST_PAGE_MAX_UP_SCROLLS + 1):
            frame = self.vision.capture()
            if self._cartridge_visible("S1", frame):
                self._status("商品卡带页", "第1页")
                return True
            if attempt >= SHOP_FIRST_PAGE_MAX_UP_SCROLLS:
                break
            self._scroll_shop_cartridges(
                scroll_amount=1,
                count=1,
                interval=0.0,
                after_sleep=SHOP_UP_SCROLL_RECOGNITION_INTERVAL,
            )
        self.task.log_warning("买：向上逐格滚动后仍未识别到剧情游戏卡1。")
        return False

    def _shop_list_top_row_index(self, frame: np.ndarray) -> int | None:
        """返回当前可见区域最上面一张卡带的全局行号（OCR 估算，一格滚轮约一行）。"""
        for row in self._shop_cartridge_ocr_rows(frame):
            position = SHOP_CARTRIDGE_ROW_INDEX.get(row.shop_id)
            if position is not None:
                return position
        return None

    def _ensure_sell_list_at_top(self) -> bool:
        """出售会话起点定位到第 1 页：先认 S1，不在则 OCR 估算位置快速上滚。"""
        for _attempt in range(3):
            frame = self.vision.capture()
            if self._cartridge_visible("S1", frame):
                self._status("商品卡带页", "第1页")
                self._sell_cartridge_page = 0
                return True
            top_row_index = self._shop_list_top_row_index(frame)
            if top_row_index is None:
                break
            self._scroll_shop_cartridges(
                scroll_amount=1,
                count=min(
                    top_row_index + SHOP_LIST_TOP_EXTRA_UP_SCROLLS,
                    SHOP_FIRST_PAGE_MAX_UP_SCROLLS,
                ),
                interval=0.0,
                after_sleep=SHOP_UP_SCROLL_RECOGNITION_INTERVAL,
            )
        # OCR 估算失败时的兜底：逐格上滚认 S1。
        if self._reset_shop_to_first_page():
            self._sell_cartridge_page = 0
            return True
        return False

    def _select_shop_cartridge_downward(self, shop_id: str) -> bool:
        """出售会话内单调向下选卡带：按目标页与当前页的差值一口气下滚。"""
        if getattr(self, "_sell_cartridge_page", None) is None:
            if not self._ensure_sell_list_at_top():
                return False
        target = SHOP_CARTRIDGE_PAGE_INDEX[shop_id]
        if target < self._sell_cartridge_page:
            # 目标在当前位置上方（如价表顺序异常）：重新定位到顶部再向下。
            if not self._ensure_sell_list_at_top():
                # 定位失败时列表位置不可信，作废会话页号避免后续条目
                # 从错误基准起算滚动距离。
                self._sell_cartridge_page = None
                return False
        current = self._sell_cartridge_page
        if target > current:
            steps = sum(
                page.scroll_down_from_previous
                for page in SHOP_CARTRIDGE_PAGES[current + 1 : target + 1]
            )
            self._scroll_shop_cartridges(
                scroll_amount=-1,
                count=steps,
                interval=0.0,
                after_sleep=0.5,
            )
        page = SHOP_CARTRIDGE_PAGES[target]
        if not self._wait_for_shop_page(page.confirmation_shop_ids, target=shop_id):
            # 落点偏差时按 OCR 实测顶部行号修正一次。
            frame = self.vision.capture()
            top_row_index = self._shop_list_top_row_index(frame)
            if top_row_index is None:
                if self._target_cartridge_in_view(shop_id, target, frame):
                    return self._select_purchase_cartridge(shop_id)
                self._sell_cartridge_page = None
                labels = "、".join(
                    SHOP_PURCHASE_REFERENCES[value].label
                    for value in page.confirmation_shop_ids
                )
                self.task.log_warning(
                    f"卖：向下滚动后未确认第{page.page_number}页边界卡带：{labels}。"
                )
                return False
            delta = SHOP_CARTRIDGE_ROW_INDEX[page.shop_ids[0]] - top_row_index
            if delta != 0:
                self._scroll_shop_cartridges(
                    scroll_amount=-1 if delta > 0 else 1,
                    count=abs(delta),
                    interval=0.0,
                    after_sleep=SHOP_UP_SCROLL_RECOGNITION_INTERVAL,
                )
            if not self._wait_for_shop_page(page.confirmation_shop_ids, target=shop_id):
                if self._target_cartridge_in_view(shop_id, target):
                    return self._select_purchase_cartridge(shop_id)
                # 修正滚动后落点仍未确认，页号已失真，作废以强制下次重新定位。
                self._sell_cartridge_page = None
                labels = "、".join(
                    SHOP_PURCHASE_REFERENCES[value].label
                    for value in page.confirmation_shop_ids
                )
                self.task.log_warning(
                    f"卖：向下滚动后未确认第{page.page_number}页边界卡带：{labels}。"
                )
                return False
        self._sell_cartridge_page = target
        return self._select_purchase_cartridge(shop_id)

    def _target_cartridge_in_view(
        self, shop_id: str, target_page: int, frame: np.ndarray | None = None
    ) -> bool:
        """The cartridge to sell in is itself on screen: that is enough.

        The page check wants two boundary cartridges of the page (第2页:
        角色游戏卡1 and 剧情游戏卡11).  A player who has not unlocked one of
        them never shows it, and 卖 stopped although the cartridge needed was
        right there (player v0.3.16 2026-11-15: 奶酪 in 剧情游戏卡19, 「向下滚动
        后未确认第2页边界卡带」).  Leo's rule: an extra cue may only help.
        """

        if frame is None:
            frame = self.vision.capture()
        if not self._cartridge_visible(shop_id, frame):  # 有备案：卖会回清单最上面再找一次，再跳过
            return False
        self.task.log_info(
            f"卖：没认到第{target_page + 1}页的边界卡带，但要找的"
            f"「{SHOP_PURCHASE_REFERENCES[shop_id].label}」就在画面上，直接选它。"
        )
        self._sell_cartridge_page = target_page
        return True

    def _scroll_shop_cartridges(
        self,
        scroll_amount: int,
        count: int,
        interval: float,
        after_sleep: float,
    ) -> None:
        self._recent_shop_scan = None
        self.task.scroll_client(
            SHOP_CARTRIDGE_SCROLL_POINT,
            scroll_amount,
            count=count,
            interval=interval,
            after_sleep=after_sleep,
        )

    def _wait_for_shop_page(
        self,
        confirmation_shop_ids: tuple[str, ...],
        timeout: float = 4.0,
        interval: float = 0.25,
        target: str = "",
    ) -> bool:
        """The page's boundary cartridges are seen, or the ``target`` itself.

        The cartridge to sell in, read on screen, is enough (Leo's rule: an
        extra cue may only help).  Waiting for a boundary cartridge the list
        no longer has (12-03: the 活动 cartridges became character ones,
        page 3 wanted E5) held the still list for 2 × 4 s with R6 right
        there, and the 10 s still-screen guard stopped 卖 first (解放版 live
        12-03, 黑啤酒炖锅 → R6 four times).
        """
        end_at = monotonic() + max(0.0, timeout)
        while monotonic() <= end_at:
            frame = self.vision.capture()
            confirmed = self._confirmed_shop_cartridge_detections(frame)
            if all(shop_id in confirmed for shop_id in confirmation_shop_ids):
                self._status("商品卡带页确认", "、".join(confirmation_shop_ids))
                self._recent_shop_scan = (monotonic(), frame, confirmed)
                return True
            if target and target in confirmed:
                self._status("商品卡带页确认", f"要找的{target}就在画面上")
                self._recent_shop_scan = (monotonic(), frame, confirmed)
                return True
            self.task.sleep(interval)  # 自己等：列表刚滚完，等它停稳再认
        return False

    def _cartridge_spec(self, shop_id: str, template: str = "") -> TemplateSpec:
        reference = SHOP_PURCHASE_REFERENCES[shop_id]
        primary = reference.cartridge_templates[0]
        file_name = template or primary
        return TemplateSpec(
            # The name keys the template cache: one entry per crop.
            name=reference.label if file_name == primary else f"{reference.label} ({file_name})",
            file_name=file_name,
            threshold=SHOP_CARTRIDGE_CONFIRM_SCORE,
            relative_roi=SHOP_CARTRIDGE_RECOGNITION_REGION,
            scale_ratios=SHOP_CARTRIDGE_SCALE_RATIOS,
        )

    @staticmethod
    def _shop_cartridge_chapter_name(shop_id: str) -> str:
        label = SHOP_PURCHASE_REFERENCES[shop_id].label
        return label.split(" ", 1)[1] if " " in label else ""

    @staticmethod
    def _shop_cartridge_text_similarity(actual: str, expected: str) -> float:
        actual_normalized = normalize_text(actual)
        expected_normalized = normalize_text(expected)
        if not actual_normalized or not expected_normalized:
            return 0.0
        return SequenceMatcher(None, actual_normalized, expected_normalized).ratio()

    @staticmethod
    def _shop_cartridge_ocr_confidence(box) -> float:
        raw = getattr(box, "confidence", getattr(box, "score", 0.0))
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return 0.0
        if value > 1.0:
            value /= 100.0
        return max(0.0, min(1.0, value))

    def _shop_cartridge_ocr_rows(
        self,
        frame: np.ndarray,
    ) -> tuple[ShopCartridgeOcrRow, ...]:
        height, width = frame.shape[:2]
        scale_x = width / FHD_1080.width
        scale_y = height / FHD_1080.height
        texts: list[ShopCartridgeOcrText] = []
        for box in self.vision.ocr_boxes(
            frame,
            "商品卡带竞争",
            relative_roi=SHOP_CARTRIDGE_OCR_RELATIVE_ROI,
        ):
            try:
                x = float(box.x)
                y = float(box.y)
                box_width = float(box.width)
                box_height = float(box.height)
            except (AttributeError, TypeError, ValueError):
                continue
            texts.append(
                ShopCartridgeOcrText(
                    text=str(getattr(box, "name", "")),
                    confidence=self._shop_cartridge_ocr_confidence(box),
                    center=(x + box_width / 2, y + box_height / 2),
                )
            )
        texts = join_split_row_numbers(texts, scale_x, scale_y)

        rows: list[ShopCartridgeOcrRow] = []
        for category in texts:
            label = normalize_text(category.text)
            match = SHOP_CARTRIDGE_CATEGORY_PATTERN.search(label)
            if match is not None:
                read_id = f"{SHOP_CARTRIDGE_CATEGORY_PREFIX[match.group(1)]}{int(match.group(2))}"
                # 角色游戏卡13-17 are the old 活动 shops since 12-03.
                shop_ids = [SHOP_CHARACTER_EVENT_IDS.get(read_id, read_id)]
            else:
                # The number alone is often not read at all (繁中 故事遊戲卡帶 1,
                # 10-24 clone): the cartridge name below it says which one.
                bare = SHOP_CARTRIDGE_BARE_CATEGORY_PATTERN.fullmatch(label)
                if bare is None:
                    continue
                prefix = SHOP_CARTRIDGE_CATEGORY_PREFIX[bare.group(1)]
                shop_ids = [
                    shop_id
                    for shop_id in SHOP_PURCHASE_REFERENCES
                    if (shop_id[0] == prefix or (prefix == "R" and shop_id in SHOP_CHARACTER_EVENT_IDS.values()))
                    and shop_id[1:].isdigit()
                ]
            shop_ids = [shop_id for shop_id in shop_ids if shop_id in SHOP_PURCHASE_REFERENCES]
            if not shop_ids:
                continue
            chapter_candidates = [
                value
                for value in texts
                if 8 * scale_y
                <= value.center[1] - category.center[1]
                <= 45 * scale_y
                and abs(value.center[0] - category.center[0]) <= 80 * scale_x
                and SHOP_CARTRIDGE_CATEGORY_PATTERN.search(
                    normalize_text(value.text)
                )
                is None
            ]
            best = None
            for shop_id in shop_ids:
                expected_name = self._shop_cartridge_chapter_name(shop_id)
                chapter = max(
                    chapter_candidates,
                    key=lambda value: (
                        self._shop_cartridge_text_similarity(value.text, expected_name),
                        value.confidence,
                    ),
                    default=None,
                )
                similarity = (
                    self._shop_cartridge_text_similarity(chapter.text, expected_name)
                    if chapter is not None
                    else 0.0
                )
                if best is None or similarity > best[2]:
                    best = (shop_id, chapter, similarity)
            shop_id, chapter, similarity = best
            if match is None and similarity < SHOP_CARTRIDGE_NAME_MIN_SIMILARITY:
                continue
            rows.append(
                ShopCartridgeOcrRow(
                    shop_id=shop_id,
                    category=category,
                    chapter=chapter,
                    name_similarity=similarity,
                )
            )
        return tuple(sorted(rows, key=lambda value: value.category.center[1]))

    def _shop_cartridge_template_candidates(
        self,
        frame: np.ndarray,
    ) -> tuple[ShopCartridgeTemplateCandidate, ...]:
        height, width = frame.shape[:2]
        peak_radius = max(5, round(20 * min(width / FHD_1080.width, height / FHD_1080.height)))
        candidates: list[ShopCartridgeTemplateCandidate] = []
        for shop_id, reference in SHOP_PURCHASE_REFERENCES.items():
            for template in shop_cartridge_templates_for_client(reference):
                matches = self.vision.match_all(
                    frame,
                    self._cartridge_spec(shop_id, template),
                    minimum_score=SHOP_CARTRIDGE_CANDIDATE_SCORE,
                    peak_radius=peak_radius,
                    max_results=30,
                )
                candidates.extend(
                    ShopCartridgeTemplateCandidate(shop_id, result, template)
                    for result in matches
                )
        return tuple(candidates)

    def _shop_cartridge_competition(
        self,
        frame: np.ndarray,
    ) -> tuple[ShopCartridgeDetection, ...]:
        height = frame.shape[0]
        cluster_radius = max(
            5,
            round(SHOP_CARTRIDGE_ROW_CLUSTER_RADIUS * height / FHD_1080.height),
        )
        ocr_link_radius = max(
            5,
            round(SHOP_CARTRIDGE_OCR_ROW_LINK_RADIUS * height / FHD_1080.height),
        )
        ocr_rows = self._shop_cartridge_ocr_rows(frame)
        clusters: list[list[ShopCartridgeTemplateCandidate]] = []
        for candidate in sorted(
            self._shop_cartridge_template_candidates(frame),
            key=lambda value: value.result.score,
            reverse=True,
        ):
            for cluster in clusters:
                if (
                    abs(candidate.result.center[1] - cluster[0].result.center[1])
                    <= cluster_radius
                ):
                    cluster.append(candidate)
                    break
            else:
                clusters.append([candidate])

        detections: list[ShopCartridgeDetection] = []
        for cluster in clusters:
            best_by_shop: dict[str, ShopCartridgeTemplateCandidate] = {}
            for candidate in cluster:
                current = best_by_shop.get(candidate.shop_id)
                if current is None or candidate.result.score > current.result.score:
                    best_by_shop[candidate.shop_id] = candidate
            ranked = sorted(
                best_by_shop.values(),
                key=lambda value: value.result.score,
                reverse=True,
            )
            if not ranked or ranked[0].result.score < SHOP_CARTRIDGE_CONFIRM_SCORE:
                continue
            nearest_ocr = min(
                ocr_rows,
                key=lambda value: abs(
                    value.category.center[1] - ranked[0].result.center[1]
                ),
                default=None,
            )
            if nearest_ocr is not None and (
                abs(nearest_ocr.category.center[1] - ranked[0].result.center[1])
                > ocr_link_radius
            ):
                nearest_ocr = None
            detections.append(
                ShopCartridgeDetection(
                    best=ranked[0],
                    runner_up=ranked[1] if len(ranked) > 1 else None,
                    ocr=nearest_ocr,
                )
            )
        return tuple(
            sorted(detections, key=lambda value: value.best.result.center[1])
        )

    def _shop_cartridge_detection_passes(
        self,
        detection: ShopCartridgeDetection,
    ) -> bool:
        ocr = detection.ocr
        return (
            self._cartridge_match_passes(
                detection.best.result,
                self._cartridge_spec(detection.best.shop_id, detection.best.template),
            )
            and detection.margin >= SHOP_CARTRIDGE_MIN_MARGIN
            and ocr is not None
            and ocr.shop_id == detection.best.shop_id
            and ocr.category.confidence >= SHOP_CARTRIDGE_OCR_MIN_CONFIDENCE
            and ocr.name_similarity >= SHOP_CARTRIDGE_NAME_MIN_SIMILARITY
        )

    def _confirmed_shop_cartridge_detections(
        self,
        frame: np.ndarray,
    ) -> dict[str, ShopCartridgeDetection]:
        candidates: dict[str, list[ShopCartridgeDetection]] = {}
        for detection in self._shop_cartridge_competition(frame):
            runner = detection.runner_up.shop_id if detection.runner_up else "-"
            ocr_id = detection.ocr.shop_id if detection.ocr else "-"
            name_similarity = detection.ocr.name_similarity if detection.ocr else 0.0
            self._status(
                f"卡带竞争 {detection.best.shop_id}",
                (
                    f"match={detection.best.result.score:.3f}, runner={runner}, "
                    f"margin={detection.margin:.3f}, OCR={ocr_id}, "
                    f"name={name_similarity:.3f}"
                ),
            )
            if self._shop_cartridge_detection_passes(detection):
                candidates.setdefault(detection.best.shop_id, []).append(detection)

        confirmed: dict[str, ShopCartridgeDetection] = {}
        for shop_id, detections in candidates.items():
            if len(detections) == 1:
                confirmed[shop_id] = detections[0]
            else:
                self.task.log_warning(
                    f"买：卡带竞争结果中{shop_id}出现{len(detections)}个有效位置，拒绝猜测。"
                )
        return confirmed

    def _cartridge_visible(self, shop_id: str, frame: np.ndarray) -> bool:
        confirmed = self._confirmed_shop_cartridge_detections(frame)
        self._recent_shop_scan = (monotonic(), frame, confirmed)
        return shop_id in confirmed

    def _cartridge_match_passes(
        self,
        result: MatchResult,
        spec: TemplateSpec,
    ) -> bool:
        # Cartridge crops are tightly calibrated local references.  Keep their
        # dedicated floor even when the task-wide threshold is configured lower,
        # otherwise a cartridge that is only partly visible at a page edge can be
        # mistaken for a complete row entry.
        return result.score >= max(spec.threshold, self.vision.threshold_for(spec))

    def _wait_for_cartridge_match(
        self,
        shop_id: str,
        timeout: float = 3.0,
        interval: float = 0.25,
    ) -> tuple[np.ndarray, TemplateSpec, MatchResult] | None:
        recent = getattr(self, "_recent_shop_scan", None)
        self._recent_shop_scan = None
        if recent is not None and monotonic() - recent[0] <= SHOP_SCAN_REUSE_SECONDS:
            # The page check just ran the full competition on a still list;
            # running it again cost ~2.5 s per cartridge (Leo 2026-10-05).
            detection = recent[2].get(shop_id)
            if detection is not None:
                return (
                    recent[1],
                    self._cartridge_spec(shop_id, detection.best.template),
                    detection.best.result,
                )
        end_at = monotonic() + max(0.0, timeout)
        while monotonic() <= end_at:
            frame = self.vision.capture()
            detection = self._confirmed_shop_cartridge_detections(frame).get(shop_id)
            if detection is not None:
                return (
                    frame,
                    self._cartridge_spec(shop_id, detection.best.template),
                    detection.best.result,
                )
            self.task.sleep(interval)
        return None

    def _same_spot_match(
        self,
        frame: np.ndarray,
        spec: TemplateSpec,
        clicked: MatchResult,
    ) -> MatchResult | None:
        """The clicked cartridge's own template, still where it was clicked.

        A click does not move the list, so the same template peaking at the
        same spot with about the same score is the same cartridge; anything
        else (the list moved, a neighbour scores there) returns None and the
        caller runs the full competition instead.
        """

        height, width = frame.shape[:2]
        scale = min(width / FHD_1080.width, height / FHD_1080.height)
        tolerance = max(4.0, SHOP_SAME_SPOT_TOLERANCE * scale)
        best = None
        for match in self.vision.match_all(
            frame,
            spec,
            minimum_score=SHOP_CARTRIDGE_CONFIRM_SCORE,
            peak_radius=max(5, round(20 * scale)),
            max_results=10,
        ):
            if (
                abs(match.center[0] - clicked.center[0]) <= tolerance
                and abs(match.center[1] - clicked.center[1]) <= tolerance
                and (best is None or match.score > best.score)
            ):
                best = match
        if best is None or best.score < clicked.score - SHOP_SAME_SPOT_SCORE_DROP:
            return None
        return best

    def _select_purchase_cartridge(self, shop_id: str) -> bool:
        # 点击可能被游戏吞掉（已实测点击后亮度仍停留在未选中基准），确认窗耗尽后重试一次。
        for _attempt in range(2):
            found = self._wait_for_cartridge_match(shop_id)
            if found is None:
                return False
            frame, spec, result = found
            self.vision.click_client(result.center, frame.shape, after_sleep=0.5)

            end_at = monotonic() + SHOP_CARTRIDGE_SELECT_CONFIRM_TIMEOUT
            while monotonic() <= end_at:
                selected_frame = self.vision.capture()
                selected_result = self._same_spot_match(selected_frame, spec, result)
                if selected_result is None:
                    selected = self._confirmed_shop_cartridge_detections(
                        selected_frame
                    ).get(shop_id)
                    selected_result = selected.best.result if selected is not None else None
                if selected_result is not None:
                    brightness = self.vision.template_brightness_ratio(
                        selected_frame,
                        spec,
                        selected_result,
                        minimum_template_gray=SHOP_CARTRIDGE_BRIGHTNESS.foreground_min_gray,
                    )
                    self._status(f"卡带亮度 {shop_id}", f"{brightness:.3f}")
                    if SHOP_CARTRIDGE_BRIGHTNESS.is_selected(brightness):
                        return True
                self.task.sleep(SHOP_CARTRIDGE_SELECT_POLL_INTERVAL)
        return False

    def _align_unfavorited_points(self, shop_id: str) -> bool:
        reference = SHOP_PURCHASE_REFERENCES[shop_id]
        desired_unfavorited = reference.unfavorited_slots
        for slot, point in SHOP_FAVORITE_POINTS.items():
            frame = self.vision.capture()
            state = self._star_state(frame, slot, point)
            if state is None:
                self._status(f"{shop_id} 收藏#{slot}", "无商品，跳过")
                continue
            if slot in desired_unfavorited:
                if state == "gray":
                    self._status(f"{shop_id} 空收藏#{slot}", "已是灰星")
                    continue
                self._status(f"{shop_id} 空收藏#{slot}", "点击取消收藏")
                self.task.operate_click(*point, after_sleep=STAR_POST_CLICK_DELAY)
                if not self._wait_for_gray_star(slot, point):
                    self.task.log_warning(
                        f"买：{reference.label} #{slot} 点击后未确认灰星或移除提示。"
                    )
                    return False
                continue

            if state == "yellow":
                self._status(f"{shop_id} 收藏#{slot}", "已是黄星")
                continue
            self._status(f"{shop_id} 收藏#{slot}", "点击加入收藏")
            self.task.operate_click(*point, after_sleep=STAR_POST_CLICK_DELAY)
            if not self._wait_for_yellow_star(slot, point):
                self.task.log_warning(
                    f"买：{reference.label} #{slot} 点击后未确认黄星或加入提示。"
                )
                return False
        return True

    def _star_spec(self, slot: int, point: tuple[float, float]) -> TemplateSpec:
        half_x = STAR_ROI_HALF_SIZE_X / FHD_1080.width
        half_y = STAR_ROI_HALF_SIZE_Y / FHD_1080.height
        return TemplateSpec(
            name=f"星标#{slot}",
            file_name=STAR_TEMPLATE_FILE,
            threshold=STAR_TEMPLATE_THRESHOLD,
            green_mask=True,
            relative_roi=(
                max(0.0, point[0] - half_x),
                max(0.0, point[1] - half_y),
                min(1.0, point[0] + half_x),
                min(1.0, point[1] + half_y),
            ),
            scale_ratios=SHOP_CARTRIDGE_SCALE_RATIOS,
            min_pixel_score=STAR_PIXEL_THRESHOLD,
            # The template is the gray star; a yellow star only just cleared
            # the pixel gate and on a picture 10 % brighter was not found at
            # all, so a page of yellow favourites read as "all gray" (=
            # nothing to buy).  Brightness stress test 2026-12-06.  The
            # shape is matched after brightness matching; colour still
            # decides yellow or gray.
            brightness_tolerant=True,
        )

    def _star_state(
        self,
        frame: np.ndarray,
        slot: int,
        point: tuple[float, float],
    ) -> str | None:
        spec = self._star_spec(slot, point)
        result = self.vision.match(frame, spec)
        self._status(
            f"星标#{slot}",
            f"match={result.score:.3f}, pixel={result.pixel_score:.3f}",
        )
        if not self.vision.passes(result, spec):
            return None
        return "yellow" if self.vision.star_is_yellow(frame, result) else "gray"

    def _wait_for_gray_star(
        self,
        slot: int,
        point: tuple[float, float],
    ) -> bool:
        toast_seen = False
        for attempt in range(STAR_VERIFY_ATTEMPTS):
            frame = self.vision.capture()
            if self._gray_star_present(frame, slot, point):
                return True
            if not toast_seen:
                text = self.vision.ocr_text(frame, "取消收藏成功提示")
                normalized = normalize_text(self.vision.simplify(text))
                self._status(f"{slot} 取消收藏提示", normalized or "-")
                if STAR_ADD_TOAST_KEYWORD in normalized:
                    self.task.log_warning(
                        f"买：收藏位#{slot} 点击后出现加入收藏提示，取消收藏未生效。"
                    )
                    return False
                if STAR_REMOVE_TOAST_KEYWORD in normalized:
                    toast_seen = True
            if attempt + 1 < STAR_VERIFY_ATTEMPTS:
                self.task.sleep(STAR_VERIFY_INTERVAL)
        return toast_seen

    def _gray_star_present(
        self,
        frame: np.ndarray,
        slot: int,
        point: tuple[float, float],
    ) -> bool:
        state = self._star_state(frame, slot, point)
        return state == "gray"

    def _wait_for_yellow_star(
        self,
        slot: int,
        point: tuple[float, float],
    ) -> bool:
        toast_seen = False
        for attempt in range(STAR_VERIFY_ATTEMPTS):
            frame = self.vision.capture()
            state = self._star_state(frame, slot, point)
            if state == "yellow":
                return True
            if not toast_seen:
                text = self.vision.ocr_text(frame, "加入收藏成功提示")
                normalized = normalize_text(self.vision.simplify(text))
                self._status(f"{slot} 加入收藏提示", normalized or "-")
                if STAR_REMOVE_TOAST_KEYWORD in normalized:
                    self.task.log_warning(
                        f"买：收藏位#{slot} 点击后出现移除收藏提示，加入收藏未生效。"
                    )
                    return False
                if STAR_ADD_TOAST_KEYWORD in normalized:
                    toast_seen = True
            if attempt + 1 < STAR_VERIFY_ATTEMPTS:
                self.task.sleep(STAR_VERIFY_INTERVAL)
        return toast_seen

    def select_shop_tab(self, shop: str) -> bool:
        try:
            reference = shop_purchase_reference(shop)
        except KeyError:
            self.task.log_warning(f"卖：价表商店没有本地商品卡带映射：{shop}。")
            return False
        return self._select_shop_cartridge_downward(reference.shop_id)

