import AppKit

// Render a locally authored, self-contained SVG onto an explicitly transparent bitmap.
guard CommandLine.arguments.count == 4,
      let image = NSImage(contentsOfFile: CommandLine.arguments[1]),
      let edge = Int(CommandLine.arguments[3]), (64...2048).contains(edge),
      image.size.width == image.size.height,
      let bitmap = NSBitmapImageRep(
          bitmapDataPlanes: nil, pixelsWide: edge, pixelsHigh: edge,
          bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
          colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
      ),
      let context = NSGraphicsContext(bitmapImageRep: bitmap)
else {
    FileHandle.standardError.write(Data("expected square SVG, PNG target and raster edge\n".utf8))
    exit(2)
}

NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = context
context.imageInterpolation = .high
let target = NSRect(x: 0, y: 0, width: edge, height: edge)
NSColor.clear.set()
target.fill(using: .copy)
image.draw(in: target, from: .zero, operation: .sourceOver, fraction: 1.0)
NSGraphicsContext.restoreGraphicsState()
guard let data = bitmap.representation(using: .png, properties: [:]) else { exit(3) }
try data.write(to: URL(fileURLWithPath: CommandLine.arguments[2]), options: .atomic)
