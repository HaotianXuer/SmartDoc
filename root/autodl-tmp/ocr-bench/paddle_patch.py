"""Workarounds for PaddleOCR 3.8.0 / PaddleOCR-VL 1.8 upstream bugs.

Bug: with a single image (batch=1, no padding) the VLM sometimes receives an
``attention_mask`` shorter than ``input_ids`` — zeros land inside the image
placeholder run.  ``get_rope_index`` filters the tokens by that mask, computes
fewer positions than the placeholder grid requires, and the slice-assign
raises ``shape mismatch: value tensor of shape [3,N] cannot be broadcast ...
[3,M]``.  It is nondeterministic across runs.

Fix: when the mask is not all-ones for a single unpadded sample, drop it —
Paddle then builds ``ones_like(input_ids)``, which is what batch=1 means.
"""
from __future__ import annotations

import functools

import numpy as np


_installed = False


def install(verbose: bool = False) -> None:
    global _installed
    if _installed:
        return
    from paddlex.inference.models.doc_vlm.modeling.paddleocr_vl import (
        _paddleocr_vl as M,
    )

    orig = M.PaddleOCRVLForConditionalGeneration.get_rope_index

    @functools.wraps(orig)
    def safe_get_rope_index(self, input_ids=None, image_grid_thw=None,
                            video_grid_thw=None, second_per_grid_ts=None,
                            attention_mask=None):
        if attention_mask is not None and input_ids is not None:
            m = np.asarray(attention_mask)
            n = int(np.prod(input_ids.shape))
            if m.ndim == 2 and m.shape == tuple(input_ids.shape):
                if int(m.sum()) != m.size:
                    if verbose:
                        print(f"[paddle_patch] dropping bad mask "
                              f"{m.shape} sum={int(m.sum())} ids={tuple(input_ids.shape)}",
                              flush=True)
                    attention_mask = None
            elif m.size != n:
                attention_mask = None
        try:
            return orig(self, input_ids=input_ids, image_grid_thw=image_grid_thw,
                        video_grid_thw=video_grid_thw,
                        second_per_grid_ts=second_per_grid_ts,
                        attention_mask=attention_mask)
        except Exception:
            if attention_mask is None:
                raise
            if verbose:
                print("[paddle_patch] retry get_rope_index without mask", flush=True)
            return orig(self, input_ids=input_ids, image_grid_thw=image_grid_thw,
                        video_grid_thw=video_grid_thw,
                        second_per_grid_ts=second_per_grid_ts,
                        attention_mask=None)

    M.PaddleOCRVLForConditionalGeneration.get_rope_index = safe_get_rope_index
    _installed = True
