import Foundation
import Vision
import AppKit

struct FrameReport: Codable {
    let path: String
    let ok: Bool
    let faceCount: Int
    let captureQuality: Double?
    let leftEyeAR: Double?
    let rightEyeAR: Double?
    let minEyeAR: Double?
    let yawDeg: Double?
    let rollDeg: Double?
    let faceAreaRatio: Double?
    let issues: [String]
}

func eyeAspectRatio(_ region: VNFaceLandmarkRegion2D?) -> Double? {
    guard let r = region, r.pointCount >= 6 else { return nil }
    let pts = r.normalizedPoints
    var minX = Double.greatestFiniteMagnitude, maxX = -Double.greatestFiniteMagnitude
    var minY = Double.greatestFiniteMagnitude, maxY = -Double.greatestFiniteMagnitude
    for p in pts {
        let x = Double(p.x), y = Double(p.y)
        if x < minX { minX = x }
        if x > maxX { maxX = x }
        if y < minY { minY = y }
        if y > maxY { maxY = y }
    }
    let w = maxX - minX
    let h = maxY - minY
    guard w > 1e-6 else { return nil }
    return (h / w * 1000.0).rounded() / 1000.0
}

func analyze(_ path: String) -> FrameReport {
    let url = URL(fileURLWithPath: path)
    guard let img = NSImage(contentsOf: url),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        return FrameReport(path: path, ok: false, faceCount: 0, captureQuality: nil, leftEyeAR: nil, rightEyeAR: nil, minEyeAR: nil, yawDeg: nil, rollDeg: nil, faceAreaRatio: nil, issues: ["unreadable_image"])
    }

    let qualReq = VNDetectFaceCaptureQualityRequest()
    let landReq = VNDetectFaceLandmarksRequest()
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do {
        try handler.perform([qualReq, landReq])
    } catch {
        return FrameReport(path: path, ok: false, faceCount: 0, captureQuality: nil, leftEyeAR: nil, rightEyeAR: nil, minEyeAR: nil, yawDeg: nil, rollDeg: nil, faceAreaRatio: nil, issues: ["vision_error:\(error.localizedDescription)"])
    }

    let qFaces = (qualReq.results ?? []).sorted { ($0.boundingBox.width * $0.boundingBox.height) > ($1.boundingBox.width * $1.boundingBox.height) }
    let lFaces = (landReq.results ?? []).sorted { ($0.boundingBox.width * $0.boundingBox.height) > ($1.boundingBox.width * $1.boundingBox.height) }

    guard let primaryQ = qFaces.first else {
        // Screen-only / B-roll frame (no face detected) — not a face-occlusion failure, report clearly
        return FrameReport(path: path, ok: true, faceCount: 0, captureQuality: nil, leftEyeAR: nil, rightEyeAR: nil, minEyeAR: nil, yawDeg: nil, rollDeg: nil, faceAreaRatio: nil, issues: ["no_face_detected"])
    }

    let qual = primaryQ.faceCaptureQuality.map { (Double($0) * 1000.0).rounded() / 1000.0 }
    let area = (Double(primaryQ.boundingBox.width * primaryQ.boundingBox.height) * 1000.0).rounded() / 1000.0
    let yawDeg = primaryQ.yaw.map { (Double($0.doubleValue) * 180.0 / Double.pi * 10.0).rounded() / 10.0 }
    let rollDeg = primaryQ.roll.map { (Double($0.doubleValue) * 180.0 / Double.pi * 10.0).rounded() / 10.0 }

    let primaryL = lFaces.first
    let leftAR = eyeAspectRatio(primaryL?.landmarks?.leftEye)
    let rightAR = eyeAspectRatio(primaryL?.landmarks?.rightEye)
    let minAR: Double? = {
        switch (leftAR, rightAR) {
        case let (l?, r?): return min(l, r)
        case let (l?, nil): return l
        case let (nil, r?): return r
        default: return nil
        }
    }()

    var issues: [String] = []
    if let q = qual, q < 0.24 {
        issues.append(String(format: "low_face_quality:%.3f", q))
    }
    if let ar = minAR, ar < 0.19 {
        issues.append(String(format: "eyes_closed_or_squinting:%.3f", ar))
    }
    if let y = yawDeg, abs(y) > 42.0 {
        issues.append(String(format: "looking_away_yaw:%.1f", y))
    }
    if let r = rollDeg, abs(r) > 22.0 {
        issues.append(String(format: "tilted_head_roll:%.1f", r))
    }
    if primaryL?.landmarks?.leftEye == nil || primaryL?.landmarks?.rightEye == nil {
        issues.append("eye_occluded_by_hand_or_crop")
    }

    return FrameReport(
        path: path,
        ok: issues.isEmpty,
        faceCount: qFaces.count,
        captureQuality: qual,
        leftEyeAR: leftAR,
        rightEyeAR: rightAR,
        minEyeAR: minAR,
        yawDeg: yawDeg,
        rollDeg: rollDeg,
        faceAreaRatio: area,
        issues: issues
    )
}

let args = Array(CommandLine.arguments.dropFirst())
let reports = args.map { analyze($0) }
let enc = JSONEncoder()
enc.outputFormatting = [.prettyPrinted, .sortedKeys]
if let data = try? enc.encode(reports), let s = String(data: data, encoding: .utf8) {
    print(s)
}
