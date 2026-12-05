// Print, as JSON, every text line macOS Vision reads in an image, with the pixel box (top-left origin) of each line and
// of each space-separated word. mask.py uses it to paint over account names, paths and lab names in terminal captures.
//   swift ocr_boxes.swift <image>
import Foundation
import Vision
import AppKit
let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { print("[]"); exit(1) }
let W = Double(cg.width), H = Double(cg.height)
let req = VNRecognizeTextRequest(); req.recognitionLevel = .accurate; req.usesLanguageCorrection = false
try? VNImageRequestHandler(cgImage: cg).perform([req])
func px(_ r: CGRect) -> [Int] { [Int(r.minX * W), Int((1 - r.maxY) * H), Int(r.width * W), Int(r.height * H)] }
var out: [[String: Any]] = []
for obs in req.results ?? [] {
    guard let c = obs.topCandidates(1).first else { continue }
    let s = c.string
    var words: [[String: Any]] = []
    var i = s.startIndex
    while i < s.endIndex {
        while i < s.endIndex && s[i] == " " { i = s.index(after: i) }
        var j = i
        while j < s.endIndex && s[j] != " " { j = s.index(after: j) }
        if i < j, let b = try? c.boundingBox(for: i..<j) { words.append(["t": String(s[i..<j]), "box": px(b.boundingBox)]) }
        i = j
    }
    out.append(["text": s, "box": px(obs.boundingBox), "words": words])
}
print(String(data: try! JSONSerialization.data(withJSONObject: out), encoding: .utf8)!)
