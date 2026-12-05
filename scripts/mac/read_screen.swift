// Prints the text macOS reads in a picture, one line for each piece it finds.
//
//     swift read_screen.swift <picture.png>

import Foundation
import Vision

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
let picture = URL(fileURLWithPath: CommandLine.arguments[1])
try VNImageRequestHandler(url: picture).perform([request])
for found in request.results ?? [] {
    if let best = found.topCandidates(1).first {
        print(best.string)
    }
}
