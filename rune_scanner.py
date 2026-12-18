import base64
import os
import numpy as np
from PIL import Image


class RuneScanner:
    """Detektor i klasyfikator run z okna Runeshape Combinations w PoE 2."""

    def __init__(self, runes_dir: str, threshold: float = 0.62, builtin_b64: dict[str, str] | None = None) -> None:
        self.runes_dir = runes_dir
        self.threshold = float(threshold)
        self.builtin_b64 = builtin_b64 or {}
        self.templates: dict[str, np.ndarray] = {}
        self._precomputed: list[tuple[str, np.ndarray, float, np.ndarray | None]] = []
        self._precomputed_keys: tuple[str, ...] = ()
        self.reload_templates()

    def reload_templates(self) -> dict[str, np.ndarray]:
        os.makedirs(self.runes_dir, exist_ok=True)
        for rname, rb64 in self.builtin_b64.items():
            p = os.path.join(self.runes_dir, f"{rname}.png")
            if not os.path.exists(p):
                try:
                    with open(p, "wb") as f:
                        f.write(base64.b64decode(rb64))
                except Exception:
                    pass

        loaded: dict[str, np.ndarray] = {}
        for fname in os.listdir(self.runes_dir):
            if fname.lower().endswith((".png", ".jpg", ".jpeg")):
                rname = os.path.splitext(fname)[0]
                try:
                    im = Image.open(os.path.join(self.runes_dir, fname)).convert("L").resize((32, 32), Image.Resampling.LANCZOS)
                    loaded[rname] = np.asarray(im, dtype=np.float32)
                except Exception:
                    pass
        self.templates = loaded
        self._rebuild_precomputed()
        return loaded

    def _rebuild_precomputed(self) -> None:
        pre: list[tuple[str, np.ndarray, float, np.ndarray | None]] = []
        for rname, r_arr in self.templates.items():
            r_norm = r_arr - r_arr.mean()
            r_denom = float(np.sqrt(np.sum(r_norm ** 2)))
            if r_denom < 1e-6:
                continue
            tmpl_28 = None
            if r_arr.shape == (32, 32):
                t28 = r_arr[2:30, 2:30].astype(np.float32)
                if t28.std() > 1e-4:
                    tmpl_28 = t28
            pre.append((rname, r_norm, r_denom, tmpl_28))
        self._precomputed = pre
        self._precomputed_keys = tuple(self.templates.keys())

    @staticmethod
    def slot_has_rune(mid: np.ndarray, gx: np.ndarray, sx: int, ex: int, bg_lum: float) -> tuple[bool, float]:
        patch = mid[:, sx + 2:ex - 2]
        if patch.size == 0 or patch.mean() <= bg_lum * 0.55:
            return False, 0.0
        cw = max(4, patch.shape[1] // 4)
        core = patch[:, cw:patch.shape[1] - cw] if patch.shape[1] > 2 * cw else patch
        if core.size == 0:
            return False, 0.0
        ink_ratio = float((core < bg_lum - 30).mean())
        if ink_ratio >= 0.78:
            return False, ink_ratio
        gx_patch = gx[:, sx + 2:ex - 2]
        gx_core = gx_patch[:, cw:gx_patch.shape[1] - cw] if gx_patch.shape[1] > 2 * cw else gx_patch
        edge_energy = float(gx_core.mean()) if gx_core.size > 0 else 0.0
        diff_ratio = float((np.abs(core - bg_lum) > 22).mean())
        has_glyph = (
            ink_ratio > 0.13
            or (ink_ratio > 0.06 and float(core.std()) > 16.0)
            or (edge_energy > 15.0 and diff_ratio > 0.12)
        )
        return has_glyph, ink_ratio

    def match_tile(self, tile_arr: np.ndarray) -> tuple[str | None, float, str | None]:
        import cv2
        t_norm = tile_arr - tile_arr.mean()
        t_denom = float(np.sqrt(np.sum(t_norm ** 2)))
        if t_denom < 1e-6:
            return None, 0.0, None

        if self._precomputed_keys != tuple(self.templates.keys()):
            self._rebuild_precomputed()
        t_pad = np.pad(tile_arr.astype(np.float32), 2, mode="edge")
        best_name = None
        best_score = -1.0
        for rname, r_norm, r_denom, tmpl_28 in self._precomputed:
            score = float(np.sum(t_norm * r_norm) / (r_denom * t_denom))
            if tmpl_28 is not None:
                res = cv2.matchTemplate(t_pad, tmpl_28, cv2.TM_CCOEFF_NORMED)
                score = max(score, float(res.max()))
            if score > best_score:
                best_score = score
                best_name = rname

        if best_name is not None and best_score >= self.threshold:
            return best_name, best_score, best_name
        return None, best_score, best_name

    def scan_band(
        self,
        grab: Image.Image,
        arr: np.ndarray,
        ry1: int,
        ry2: int,
        tx1: int,
        fixed_grid: tuple[int, int, int] | None = None,
    ) -> list[dict]:
        import cv2
        row_h = max(24, ry2 - ry1)
        band = arr[ry1:ry2, :max(10, tx1 - 8), :]
        if band.size == 0:
            return []
        pad_y = max(2, row_h // 7)
        gray = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY).astype(np.float32)
        mid = gray[pad_y:max(pad_y + 4, row_h - pad_y), :]
        col_mean = mid.mean(axis=0)
        gx = np.abs(cv2.Sobel(mid, cv2.CV_32F, 1, 0, ksize=3))
        edge_col = gx.mean(axis=0)

        bg_lum = float(np.percentile(col_mean, 85))
        parchment_xs = np.where(col_mean > bg_lum * 0.72)[0]
        if len(parchment_xs) == 0:
            return []
        x0_min = int(parchment_xs[0])
        ink_col = (mid < bg_lum - 28).mean(axis=0)

        right_cols = np.where(col_mean > bg_lum * 0.90)[0]
        strip_h = row_h * 0.85
        strip_cy = (ry1 + ry2) / 2.0
        if len(right_cols) > 5:
            empty_prof = gray[:, right_cols[-min(20, len(right_cols)):]].mean(axis=1)
            bright_rows = np.where(empty_prof > bg_lum * 0.78)[0]
            if len(bright_rows) >= 16:
                strip_h = float(bright_rows[-1] - bright_rows[0] + 1)
                strip_cy = ry1 + float(bright_rows[0] + bright_rows[-1]) / 2.0

        def _count_slots(x0_c: int, tw_c: int, step_c: int) -> int:
            cnt = 0
            for k in range(10):
                sx = x0_c + k * step_c
                ex = sx + tw_c
                if ex >= len(col_mean):
                    break
                ok, _ = self.slot_has_rune(mid, gx, sx, ex, bg_lum)
                if not ok:
                    break
                cnt += 1
            return cnt

        if fixed_grid is not None:
            x0, tw, step = fixed_grid
            n_slots = _count_slots(x0, tw, step)
            if n_slots < 1:
                return []
        else:
            win_w = arr.shape[1]
            w_min = max(18, int(strip_h * 0.88), int(win_w * 0.052))
            w_max = min(max(w_min + 2, int(strip_h * 0.98)), max(w_min + 2, int(win_w * 0.070)))
            s_min = max(22, int(win_w * 0.068))
            s_max = max(s_min + 2, int(win_w * 0.085))
            x0_hi = min(len(col_mean) - w_min, x0_min + max(6, int(strip_h * 0.38)))
            best_score = -1e9
            best_params = None

            for x0_c in range(max(0, x0_min - 1), max(x0_min, x0_hi)):
                for tw_c in range(w_min, w_max + 1):
                    g_min = max(7, int(round(tw_c * 0.25)), s_min - tw_c)
                    g_max = min(max(g_min + 1, int(round(tw_c * 0.35))), s_max - tw_c)
                    if g_max < g_min:
                        continue
                    for gap in range(g_min, g_max + 1):
                        step_c = tw_c + gap
                        slot_scores = []
                        for k in range(10):
                            sx = x0_c + k * step_c
                            ex = sx + tw_c
                            if ex >= len(col_mean):
                                break
                            ok, ink_ratio = self.slot_has_rune(mid, gx, sx, ex, bg_lum)
                            if not ok:
                                if ink_ratio >= 0.78:
                                    slot_scores = []
                                elif slot_scores:
                                    emp_ink = float(ink_col[sx:min(len(col_mean), ex)].mean())
                                    slot_scores[-1] += (1.0 - emp_ink * 4.0) * 15.0
                                break
                            b_left = float(edge_col[max(0, sx - 1):min(len(edge_col), sx + 2)].max())
                            b_right = float(edge_col[max(0, ex - 1):min(len(edge_col), ex + 2)].max())
                            s = (b_left + b_right) * 0.5
                            gx1 = ex + 1
                            gx2 = min(len(col_mean), sx + step_c - 1)
                            if gx2 > gx1:
                                g_ink = float(ink_col[gx1:gx2].mean())
                                g_ink_max = float(ink_col[gx1:gx2].max())
                                g_lum = float(col_mean[gx1:gx2].mean()) / max(1.0, bg_lum)
                                s += g_lum * 30.0 - g_ink * 120.0 - g_ink_max * 50.0
                            slot_scores.append(s)
                        if len(slot_scores) >= 2:
                            mean_score = float(np.mean(slot_scores)) - abs(tw_c - strip_h * 0.91) * 0.6
                            if mean_score > best_score:
                                best_score = mean_score
                                best_params = (x0_c, tw_c, step_c, len(slot_scores))

            if not best_params:
                return []
            x0, tw, step, n_slots = best_params

        if n_slots > 10 or x0 > arr.shape[1] * 0.18:
            return []

        tile_y1 = max(0, int(round(strip_cy - tw / 2.0)))
        tile_y2 = min(arr.shape[0], tile_y1 + tw)

        tiles = []
        for k in range(n_slots):
            a = x0 + k * step
            b = a + tw
            crop_raw = grab.crop((a, tile_y1, b, tile_y2))
            tile_img = crop_raw.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
            name, score, cand = self.match_tile(np.asarray(tile_img, dtype=np.float32))
            tiles.append({
                "rect": (a, tile_y1, b, tile_y2),
                "name": name,
                "score": score,
                "cand": cand,
                "crop": crop_raw,
                "grid": (x0, tw, step),
            })
        return tiles

    def detect_tiles_in_row(
        self,
        grab: Image.Image,
        text_rect: tuple[int, int, int, int],
        fixed_grid: tuple[int, int, int] | None = None,
    ) -> list[dict]:
        tx1, ty1, tx2, ty2 = text_rect
        if tx1 <= int(grab.width * 0.40):
            return []
        arr = np.asarray(grab)
        yc = (ty1 + ty2) // 2
        row_h = max(24, int((ty2 - ty1) * 1.55))
        ry1 = max(0, yc - row_h // 2)
        ry2 = min(arr.shape[0], yc + row_h // 2)
        tiles = self.scan_band(grab, arr, ry1, ry2, tx1, fixed_grid=fixed_grid)
        if not tiles and ty1 > int(row_h * 1.7):
            ry1_up = max(0, ty1 - int(row_h * 1.10))
            ry2_up = max(ry1_up + 12, ty1)
            tiles = self.scan_band(grab, arr, ry1_up, ry2_up, max(tx1, tx2), fixed_grid=fixed_grid)
        return tiles

    def detect_rows_with_consensus(self, grab: Image.Image, rects: list[tuple[int, int, int, int]]) -> list[list[dict]]:
        rows_tiles = [self.detect_tiles_in_row(grab, r) for r in rects]
        grids = [t[0]["grid"] for t in rows_tiles if t and len(t) >= 3 and "grid" in t[0]]
        if not grids:
            grids = [t[0]["grid"] for t in rows_tiles if t and "grid" in t[0]]
        if not grids:
            return rows_tiles
        med_x0 = int(round(float(np.median([g[0] for g in grids]))))
        med_tw = int(round(float(np.median([g[1] for g in grids]))))
        med_step = int(round(float(np.median([g[2] for g in grids]))))
        med_grid = (med_x0, med_tw, med_step)
        refined = []
        for r, tiles in zip(rects, rows_tiles):
            if tiles and "grid" in tiles[0]:
                gx0, gtw, gstep = tiles[0]["grid"]
                if abs(gx0 - med_x0) > 2 or abs(gtw - med_tw) > 2 or abs(gstep - med_step) > 2:
                    new_tiles = self.detect_tiles_in_row(grab, r, fixed_grid=med_grid)
                    refined.append(new_tiles if new_tiles else tiles)
                    continue
            refined.append(tiles)
        return refined
