"""Draw sample pictures with real system fonts, so Arabic is shaped correctly."""

from pathlib import Path

from AppKit import (
    NSBitmapImageRep,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSImage,
    NSMakeRect,
    NSRectFill,
)
from Foundation import NSString

JPEG = 3


def draw(path: Path, text: str, size: float = 64, photo: Path | None = None) -> Path:
    bitmap = NSBitmapImageRep.alloc()
    bitmap = bitmap.initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(  # noqa: E501
        None, 800, 800, 8, 4, True, False, "NSCalibratedRGBColorSpace", 0, 0
    )
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(
        NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap)
    )
    NSColor.colorWithRed_green_blue_alpha_(0.1, 0.3, 0.6, 1).set()
    NSRectFill(NSMakeRect(0, 0, 800, 800))
    if photo is not None:
        picture = NSImage.alloc().initWithContentsOfFile_(str(photo))
        picture.drawInRect_(NSMakeRect(100, 0, 600, 600))
    style = {
        NSFontAttributeName: NSFont.boldSystemFontOfSize_(size),
        NSForegroundColorAttributeName: NSColor.whiteColor(),
    }
    NSString.stringWithString_(text).drawInRect_withAttributes_(NSMakeRect(60, 40, 700, 720), style)
    NSGraphicsContext.restoreGraphicsState()
    bitmap.representationUsingType_properties_(JPEG, {}).writeToFile_atomically_(str(path), True)
    return path
