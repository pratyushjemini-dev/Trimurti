"""
Krīya Vision & Screen Inspection Tools.
Provides screenshot capture, screen state observation, multimodal visual understanding,
and before/after screen difference detection through Trinetra and computer adapter.
"""

from typing import Dict, Any, Optional
from app.services.computer import computer_adapter


def take_screenshot(filename: Optional[str] = None) -> Dict[str, Any]:
    """Capture a screenshot quietly using native macOS screencapture."""
    return computer_adapter.take_screenshot(filename)


def inspect_screen() -> Dict[str, Any]:
    """Capture current screen and inspect active frontmost application for Trinetra vision."""
    from app.services.trinetra import trinetra_service
    return trinetra_service.observe_screen()


def observe_screen() -> Dict[str, Any]:
    """Capture current screen, optimize image, and retrieve frontmost app state for Trinetra."""
    from app.services.trinetra import trinetra_service
    return trinetra_service.observe_screen()


async def understand_screen(
    image_ref: Optional[str] = None,
    question: Optional[str] = None,
) -> Dict[str, Any]:
    """Analyze the screen using Trinetra vision understanding or verified macOS UI inspection."""
    from app.services.trinetra import trinetra_service
    ref = image_ref or trinetra_service._latest_screenshot_ref
    if not ref:
        obs = trinetra_service.observe_screen()
        ref = obs.get("image_ref")
    return await trinetra_service.understand_screen(image_ref=ref, question=question)


def detect_screen_change(image_ref_before: str, image_ref_after: str) -> Dict[str, Any]:
    """Compare before and after screenshots to verify visual state change."""
    from app.services.trinetra import trinetra_service
    return trinetra_service.detect_screen_change(image_ref_before, image_ref_after)
