// Use the same cleaned square art for the app icon and window header.
import AppKit

let folder=URL(fileURLWithPath:CommandLine.arguments[1])
let output=URL(fileURLWithPath:CommandLine.arguments[2])
let artwork=NSImage(contentsOfFile:CommandLine.arguments[3])!
let bounds=NSRect(origin:.zero,size:artwork.size)
let mark=output.deletingLastPathComponent().appendingPathComponent("CialloMark.png")
try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)

func representation(_ pixels:Int, tile:Bool) throws -> Data {
    let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:pixels,pixelsHigh:pixels,bitsPerSample:8,
        samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.saveGraphicsState()
    defer{NSGraphicsContext.restoreGraphicsState()}
    let context=NSGraphicsContext(bitmapImageRep:rep)!
    NSGraphicsContext.current=context
    context.imageInterpolation = .high
    context.cgContext.scaleBy(x:CGFloat(pixels)/1024,y:CGFloat(pixels)/1024)
    let inset:CGFloat=tile ? (pixels<=32 ? 50:100):0
    let rect=NSRect(x:inset,y:inset,width:1024-2*inset,height:1024-2*inset)
    let radius=rect.width*0.224
    let shape=NSBezierPath(roundedRect:rect,xRadius:radius,yRadius:radius)
    if tile {
        NSGraphicsContext.saveGraphicsState()
        let shadow=NSShadow()
        shadow.shadowOffset=NSSize(width:0,height:-12)
        shadow.shadowBlurRadius=18
        shadow.shadowColor=NSColor.black.withAlphaComponent(0.22)
        shadow.set()
        NSColor.white.setFill();shape.fill()
        NSGraphicsContext.restoreGraphicsState()
        shape.addClip()
    }
    // Give the star and wink a little more space in the smallest Finder sizes.
    let fraction:CGFloat = pixels<=32 ? 0.74 : (tile ? 1:0.90)
    let edge=min(bounds.width,bounds.height)*fraction
    let source=NSRect(x:(bounds.width-edge)*0.55,y:(bounds.height-edge)*0.27,width:edge,height:edge)
    artwork.draw(in:rect,from:source,operation:.sourceOver,fraction:1)
    if tile {
        NSColor.black.withAlphaComponent(0.09).setStroke()
        shape.lineWidth=max(3,1000/CGFloat(pixels));shape.stroke()
    }
    context.flushGraphics()
    return rep.representation(using:.png,properties:[:])!
}
try representation(160,tile:false).write(to:mark)
for scale in [1,2] {
    for size in [16,32,128,256,512] {
        let name="icon_\(size)x\(size)"+(scale==2 ? "@2x":"")+".png"
        try representation(size*scale,tile:true).write(to:folder.appendingPathComponent(name))
    }
}

// ICNS permits PNG data for the modern standard and Retina representations.
func record(_ type:String,_ bytes:Data)->Data {
    var out=Data(type.utf8)
    var length=UInt32(8+bytes.count).bigEndian
    withUnsafeBytes(of:&length){out.append(contentsOf:$0)}
    out.append(bytes)
    return out
}
var icons=Data()
for (type,name) in [("icp4","16x16"),("icp5","32x32"),("ic07","128x128"),("ic08","256x256"),("ic09","512x512"),
                    ("ic11","16x16@2x"),("ic12","32x32@2x"),("ic13","128x128@2x"),("ic14","256x256@2x"),("ic10","512x512@2x")] {
    let data=try Data(contentsOf:folder.appendingPathComponent("icon_"+name+".png"))
    icons.append(record(type,data))
}
try record("icns",icons).write(to:URL(fileURLWithPath:CommandLine.arguments[2]))
