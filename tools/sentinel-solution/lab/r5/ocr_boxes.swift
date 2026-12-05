// Round 5 lab: print each text line macOS Vision reads in an image with its box in pixels (x, y from the top, w, h),
// tab-separated, so redact_shot.py can cover the lab identity inside a terminal, which renders to a canvas the
// screenshot driver's DOM scrub cannot reach.   swift ocr_boxes.swift <image>
import Foundation
import Vision
import AppKit
let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { print("unreadable"); exit(1) }
let W = Double(cg.width), H = Double(cg.height)
let req = VNRecognizeTextRequest(); req.recognitionLevel = .accurate; req.usesLanguageCorrection = false
try? VNImageRequestHandler(cgImage: cg).perform([req])
for o in req.results ?? [] {
    guard let c = o.topCandidates(1).first else { continue }
    // character-level boxes for each word, so a match can be covered without the rest of the line
    let s = c.string
    var i = s.startIndex
    while i < s.endIndex {
        let j = s[i...].firstIndex(of: " ") ?? s.endIndex
        if i < j, let b = try? c.boundingBox(for: i..<j) {
            let r = b.boundingBox
            print(String(format: "%.0f\t%.0f\t%.0f\t%.0f\t%@", r.minX * W, (1 - r.maxY) * H, r.width * W, r.height * H, String(s[i..<j])))
        }
        i = j < s.endIndex ? s.index(after: j) : j
    }
}
