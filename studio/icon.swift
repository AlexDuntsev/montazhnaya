import Cocoa
let file=URL(fileURLWithPath:CommandLine.arguments[1])
for size in [16,32,128,256,512] {
 for multiple in 1...2 {
  let n=size*multiple
  let image=NSImage(size:NSSize(width:1024,height:1024))
  image.lockFocus()
  let rect=NSRect(x:84,y:84,width:856,height:856)
  let box=NSBezierPath(roundedRect:rect,xRadius:196,yRadius:196)
  let shadow=NSShadow();shadow.shadowColor=NSColor.black.withAlphaComponent(0.35);shadow.shadowOffset=NSSize(width:0,height:-15);shadow.shadowBlurRadius=24
  NSGraphicsContext.saveGraphicsState();shadow.set();NSColor.black.setFill();box.fill();NSGraphicsContext.restoreGraphicsState()
  NSGradient(starting:NSColor(srgbRed:0.92,green:1,blue:0.58,alpha:1),ending:NSColor(srgbRed:0.73,green:0.91,blue:0.23,alpha:1))!.draw(in:box,angle:-78)
  NSColor.white.withAlphaComponent(0.55).setStroke();box.lineWidth=7;box.stroke()
  let play=NSBezierPath()
  play.move(to:NSPoint(x:274,y:314));play.line(to:NSPoint(x:274,y:713))
  play.curve(to:NSPoint(x:323,y:762),controlPoint1:NSPoint(x:274,y:746),controlPoint2:NSPoint(x:293,y:762))
  play.line(to:NSPoint(x:504,y:762));play.line(to:NSPoint(x:311,y:280))
  play.curve(to:NSPoint(x:274,y:314),controlPoint1:NSPoint(x:291,y:283),controlPoint2:NSPoint(x:274,y:296));play.close()
  play.move(to:NSPoint(x:392,y:263));play.line(to:NSPoint(x:589,y:751));play.line(to:NSPoint(x:779,y:557))
  play.curve(to:NSPoint(x:774,y:462),controlPoint1:NSPoint(x:806,y:530),controlPoint2:NSPoint(x:805,y:490))
  play.line(to:NSPoint(x:552,y:282));play.curve(to:NSPoint(x:505,y:263),controlPoint1:NSPoint(x:538,y:270),controlPoint2:NSPoint(x:518,y:263));play.close()
  NSGradient(starting:NSColor(srgbRed:0.16,green:0.18,blue:0.12,alpha:1),ending:NSColor(srgbRed:0.055,green:0.06,blue:0.045,alpha:1))!.draw(in:play,angle:-90)
  image.unlockFocus()
  let bitmap=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
  NSGraphicsContext.saveGraphicsState();NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:bitmap);NSGraphicsContext.current?.imageInterpolation = .high
  image.draw(in:NSRect(x:0,y:0,width:n,height:n))
  NSGraphicsContext.restoreGraphicsState()
  try! bitmap.representation(using:.png,properties:[:])!.write(to:file.appendingPathComponent("icon_\(size)x\(size)"+(multiple==2 ? "@2x":"")+".png"))
 }
}
