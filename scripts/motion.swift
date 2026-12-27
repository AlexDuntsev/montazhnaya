// Generate the bundled sprite sheets with swift scripts/motion.swift studio/web/motion
import Cocoa

let cols = 8, rows = 6, cell = 360, thumbSize = 180, totalFrames = 48
let atlasW = cols * cell, atlasH = rows * cell
let lime = NSColor(red: 0xDC/255, green: 0xFA/255, blue: 0x6B/255, alpha: 1)
let lilac = NSColor(red: 0xC2/255, green: 0xA3/255, blue: 0xFF/255, alpha: 1)
let dark = NSColor(red: 0.08, green: 0.06, blue: 0.12, alpha: 1)
let white = NSColor.white

func stroke(_ p: NSBezierPath, _ c: NSColor, _ w: CGFloat, shadow: Bool = true) {
    if shadow { let sp = p.copy() as! NSBezierPath
        let t = AffineTransform(translationByX: 3, byY: -3)
        sp.transform(using: t); dark.withAlphaComponent(0.7).setStroke()
        sp.lineWidth = w + 4; sp.lineCapStyle = .round; sp.stroke() }
    dark.setStroke(); p.lineWidth = w + 3; p.lineCapStyle = .round; p.stroke()
    c.setStroke(); p.lineWidth = w; p.stroke()
}
func fill(_ p: NSBezierPath, _ c: NSColor, shadow: Bool = true) {
    if shadow { let sp = p.copy() as! NSBezierPath
        sp.transform(using: AffineTransform(translationByX: 3, byY: -3))
        dark.withAlphaComponent(0.7).setFill(); sp.fill() }
    dark.setStroke(); p.lineWidth = 3; p.stroke(); c.setFill(); p.fill()
}

// Clip phases are evaluated by frame. Redrawing a thumbnail uses the same geometry.
func fast(_ t: CGFloat) -> CGFloat { 1 - pow(1-min(1,max(0,t)),3) }
func pop(_ t: CGFloat) -> CGFloat {
    let q = min(1,max(0,t)) - 1
    return 1 + 2.45*q*q*q + 1.45*q*q
}

func point(_ c: CGPoint, _ angle: CGFloat, _ distance: CGFloat) -> CGPoint {
    CGPoint(x:c.x+cos(angle)*distance, y:c.y+sin(angle)*distance)
}

func line(_ a: CGPoint, _ b: CGPoint, _ color: NSColor, _ width: CGFloat) {
    let p=NSBezierPath()
    p.move(to:a)
    p.line(to:b)
    stroke(p,color,width)
}

func star(_ c: CGPoint, _ r: CGFloat, _ a: CGFloat, _ color: NSColor) {
    if r<1 {return}
    let p=NSBezierPath()
    p.move(to:point(c,a,r))
    for k in 0..<4 {
        let start = a + CGFloat(k) * .pi / 2
        let end = start + .pi/2
        p.curve(to:point(c,end,r),controlPoint1:point(c,start,r*0.22),controlPoint2:point(c,end,r*0.22))
    }
    p.close()
    p.lineJoinStyle = .round
    fill(p,color)
}

func drawRing(_ f: Int, _ ctx: CGRect) {
    let t = CGFloat(f)/47, c=CGPoint(x:ctx.midX,y:ctx.midY)
    let angle = (1-pow(1-min(1,t/0.43),2)) * .pi*2.15
    let r = 126 + 3*sin(t * .pi*4)
    if f==0 {return}
    let p = NSBezierPath()
    p.lineJoinStyle = .round
    for i in 0...108 {
        let a = 0.66 - CGFloat(i)/108*angle
        let radius = r + sin(3*a)*4 + sin(7*a)*2 + cos(2*a)*8
        let q = point(c,a,radius)
        if i==0 {p.move(to:q)} else {p.line(to:q)}
    }
    stroke(p,lime,13)
    let q=point(c,0.66,127)
    if f>14 {
        let rise=pop(CGFloat(f-14)/6)
        for k in -1...1 {
            let a=0.66+CGFloat(k)*0.63
            line(point(q,a,22),point(q,a,22+rise*(k==0 ? 34 : 24)),white,7)
        }
    }
}

func drawArrow(_ f: Int, _ ctx: CGRect) {
    let t = CGFloat(f)/47, len=fast(t/0.42)
    if len==0 {return}
    let y = 63 + 13*cos(t * .pi*6)
    // Restrict the quadratic curve to its first fraction; the head follows its tangent.
    func curve(_ k: CGFloat) -> CGPoint {
        let u=1-k
        return CGPoint(x:44*u*u+2*255*k*u+276*k*k, y:259*u*u+2*329*k*u+y*k*k)
    }
    let tip=curve(len)
    let p=NSBezierPath()
    p.move(to:curve(0))
    p.curve(to:tip,controlPoint1:CGPoint(x:44+2*len*(255-44)/3,y:259+2*len*70/3),
            controlPoint2:CGPoint(x:tip.x-2*len*((1-len)*211+len*21)/3,
                                  y:tip.y-2*len*((1-len)*70+len*(y-329))/3))
    stroke(p,lilac,20)
    let prev=curve(max(0,len-0.02))
    let a=atan2(prev.y-tip.y,prev.x-tip.x)
    let r=68*pop((t-0.095)/0.17)
    if r>2 {
        let h=NSBezierPath()
        h.move(to:point(tip,a-0.77,r))
        h.line(to:tip)
        h.line(to:point(tip,a+0.77,r))
        h.lineJoinStyle = .round
        stroke(h,white,19)
    }
}

func drawUnderline(_ f: Int, _ ctx: CGRect) {
    let t = CGFloat(f)/47
    for k in 0...1 {
        let d=fast((t-CGFloat(k)*0.13)/0.28)
        if d==0 {continue}
        let p=NSBezierPath()
        for i in 0...48 {
            let a=d*CGFloat(i)/48
            let x = k==0 ? 34+292*a : 294-217*a
            let y = (k==0 ? 196 : 163)+5*sin(x/48+t*3)+0.06*(x-180)
            let pt=CGPoint(x:x,y:y)
            if i==0 {p.move(to:pt)} else {p.line(to:pt)}
        }
        stroke(p,k==0 ? lime : lilac, k==0 ? 18 : 10)
    }
}

func drawTarget(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47, s=pop(t/0.32)
    let sz=152-47*s+4*cos(t * .pi*6)
    for dx:CGFloat in [-1,1] {
        for dy:CGFloat in [-1,1] {
            let x=ctx.midX+dx*sz, y=ctx.midY+dy*sz
            let p=NSBezierPath()
            p.move(to:CGPoint(x:x-dx*48*s,y:y))
            p.line(to:CGPoint(x:x,y:y))
            p.line(to:CGPoint(x:x,y:y-dy*48*s))
            p.lineJoinStyle = .round
            stroke(p,lime,13)
        }
    }
    if f>6 {
        let c=CGPoint(x:ctx.midX,y:ctx.midY)
        for i in 0...3 {
            let a = CGFloat(i) * .pi/2
            let r = 15 + 3*cos(t * .pi*6)
            line(point(c,a,r),point(c,a,r+15*s),white,6)
        }
    }
}

func drawImpact(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47, s=pop(t/0.19)
    if s<0.01 {return}
    let c=CGPoint(x:ctx.midX,y:ctx.midY)
    for k in 0..<2 {
        let p=NSBezierPath()
        p.lineJoinStyle = .round
        for i in 0..<22 {
            let a=CGFloat(i) * .pi/11+0.08*sin(t*16)+CGFloat(k)*0.04
            let rad:CGFloat = i%2==0 ? (i%6==0 ? 142 : 118) : (i%3==0 ? 58 : 78)
            let q=point(c,a,rad*s*(k==0 ? 1 : 0.69))
            if i==0 {p.move(to:q)} else {p.line(to:q)}
        }
        p.close()
        fill(p,k==0 ? lilac : lime,shadow:k==0)
    }
    star(c,48*s,t*0.65,white)
}

func drawBolt(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47
    let pts:[(CGFloat,CGFloat)]=[(7,114),(-64,-14),(-6,-8),(-34,-122),(70,34),(11,24),(58,114)]
    for i in 0...2 {
        let s=pop((t-CGFloat(i)*0.07)/0.22)*(i==0 ? 1.07 : 0.41)
        if s<0.01 {continue}
        let x=ctx.midX+(i==0 ? 0 : (i==1 ? -100 : 98))
        let y=ctx.midY+(i==0 ? 0 : (i==1 ? 44 : -38))+6*sin(t*24+CGFloat(i)*2)
        let p=NSBezierPath()
        p.lineJoinStyle = .round
        for (j,a) in pts.enumerated() {
            let q=CGPoint(x:x+a.0*s,y:y+a.1*s)
            if j==0 {p.move(to:q)} else {p.line(to:q)}
        }
        p.close()
        fill(p,i==0 ? lime : (i==1 ? white : lilac))
    }
}

func drawSparkle(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47
    let sparks:[(CGFloat,CGFloat,CGFloat,CGFloat,NSColor)]=[
        (0,0,85,0,lime),(99,-60,42,0.11,lilac),(-87,76,45,0.15,white),
        (74,87,27,0.22,lime),(-80,-85,38,0.07,lilac),(-121,0,19,0.26,lime)]
    for (x,y,r,d,col) in sparks {
        let s=pop((t-d)/0.24)*(0.91+0.14*cos(t*16+d*66))
        star(CGPoint(x:ctx.midX+x,y:ctx.midY+y),r*s,(t-0.35)*0.6,col)
    }
}

func label(_ str: String, _ c: CGPoint, _ size: CGFloat, _ tilt: CGFloat, _ color: NSColor) {
    if size<2 {return}
    NSGraphicsContext.saveGraphicsState()
    let g=NSGraphicsContext.current!.cgContext
    g.translateBy(x:c.x,y:c.y)
    g.rotate(by:tilt)
    let font=NSFont.systemFont(ofSize:size,weight:.black)
    let word=NSAttributedString(string:str,attributes:[.font:font,.foregroundColor:color])
    let pt=CGPoint(x:-word.size().width/2,y:-word.size().height/2)
    let behind=NSAttributedString(string:str,attributes:[.font:font,.foregroundColor:dark,.strokeColor:dark,.strokeWidth:-5])
    behind.draw(at:CGPoint(x:pt.x+4,y:pt.y-6))
    behind.draw(at:pt)
    word.draw(at:pt)
    NSGraphicsContext.restoreGraphicsState()
}

func drawQuestion(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47
    let wobble=sin(t*22)*0.08
    label("?",CGPoint(x:132,y:192),216*pop(t/0.19),0.14+wobble,lime)
    label("!",CGPoint(x:236,y:168),201*pop((t-0.09)/0.21),-0.15+wobble,lilac)
    star(CGPoint(x:299,y:266),32*pop((t-0.2)/0.12),t,white)
    star(CGPoint(x:56,y:106),21*pop((t-0.13)/0.12),-t,white)
}

func drawPlus(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47, s=pop(t/0.25)
    let y=ctx.midY+60*(t-0.44)
    label("+1",CGPoint(x:ctx.midX-4,y:y),168*s,0.09,lime)
    star(CGPoint(x:295,y:y+72),32*pop((t-0.12)/0.22),t*1.6,white)
    star(CGPoint(x:65,y:y-68),23*pop((t-0.2)/0.22),t,lilac)
}

func drawConfetti(_ f: Int, _ ctx: CGRect) {
    let t=CGFloat(f)/47
    let colors=[lime,lilac,white,NSColor(red:1,green:0.43,blue:0.37,alpha:1),
                NSColor(red:0.4,green:0.8,blue:1,alpha:1)]
    srand48(42)
    for i in 0..<44 {
        let delay=CGFloat(drand48())*0.16
        let x=CGFloat(drand48()-0.5)*30
        let vx=CGFloat(drand48()-0.5)*248
        let vy=CGFloat(drand48())*162+272
        let size=CGFloat(11+drand48()*11)
        let spin=CGFloat(drand48())*15
        let phase=CGFloat(drand48())*6
        let p=(t-delay)/(1-delay)
        if p<=0 {continue}
        let cx=ctx.midX+x+vx*fast(p)+5*sin(p*12+phase)
        let cy=ctx.midY-24+vy*p-386*p*p
        let width=size*fast(p*10)
        let h=width*(0.2+0.38*abs(cos(p*spin+phase)))
        let shape=NSBezierPath(roundedRect:NSRect(x:-width/2,y:-h/2,width:width,height:h),xRadius:2,yRadius:2)
        shape.transform(using:AffineTransform(rotationByRadians:p*spin+phase))
        shape.transform(using:AffineTransform(translationByX:cx,byY:cy))
        fill(shape,colors[i%colors.count],shadow:false)
    }
}

typealias DrawFunc = (Int, CGRect) -> Void
let effects: [(String, DrawFunc)] = [
    ("ring", drawRing), ("arrow", drawArrow), ("underline", drawUnderline),
    ("target", drawTarget), ("impact", drawImpact), ("bolt", drawBolt),
    ("sparkle", drawSparkle), ("question", drawQuestion), ("plus", drawPlus), ("confetti", drawConfetti)]

func renderFrame(_ draw: DrawFunc, frame: Int, size: Int) -> NSBitmapImageRep {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    let gctx = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = gctx
    gctx.cgContext.clear(CGRect(x:0,y:0,width:size,height:size))
    let scale = CGFloat(size)/CGFloat(cell)
    gctx.cgContext.scaleBy(x:scale,y:scale)
    gctx.cgContext.setAlpha(min(1,CGFloat(frame)/2,CGFloat(totalFrames-1-frame)/6))
    gctx.cgContext.beginTransparencyLayer(auxiliaryInfo:nil)
    draw(frame, CGRect(x:18,y:18,width:324,height:324))
    gctx.cgContext.endTransparencyLayer()
    NSGraphicsContext.restoreGraphicsState()
    return rep
}

func makeAtlas(_ draw: @escaping DrawFunc) -> NSBitmapImageRep {
    let atlas = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: atlasW, pixelsHigh: atlasH,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    let gctx = NSGraphicsContext(bitmapImageRep: atlas)!
    NSGraphicsContext.current = gctx
    gctx.cgContext.clear(CGRect(x:0,y:0,width:atlasW,height:atlasH))
    for f in 0..<totalFrames {
        let col = f % cols, row = f / cols
        let rep = renderFrame(draw, frame: f, size: cell)
        guard let cg = rep.cgImage else { continue }
        // flip: NSBitmapImageRep y=0 is bottom, we want row 0 at top
        let x = col * cell, y = row * cell
        gctx.cgContext.draw(cg, in: CGRect(x: x, y: atlasH - y - cell, width: cell, height: cell))
    }
    NSGraphicsContext.restoreGraphicsState()
    return atlas
}

func savePNG(_ rep: NSBitmapImageRep, _ path: String) {
    guard let data = rep.representation(using: .png, properties: [:]) else {
        fputs("Failed to encode \(path)\n", stderr); exit(1) }
    try! data.write(to: URL(fileURLWithPath: path))
}

// MAIN
guard CommandLine.arguments.count > 1 else { fputs("Usage: motion <output_dir>\n", stderr); exit(1) }
let outDir = CommandLine.arguments[1]
try! FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

for (name, draw) in effects {
    let atlas = makeAtlas(draw)
    savePNG(atlas, "\(outDir)/\(name).png")
    // thumb from frame 19
    let thumb = renderFrame(draw, frame: 19, size: thumbSize)
    savePNG(thumb, "\(outDir)/\(name)-thumb.png")
    print("  \(name) ✓")
}
print("Done: \(outDir)")
