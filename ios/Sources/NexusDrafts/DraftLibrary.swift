import Foundation

public enum DraftError: Error, LocalizedError {
    case invalid, tooLarge, capacity, missing, conflict
    public var errorDescription: String? {
        switch self {
        case .invalid: return "Invalid draft or backup."
        case .tooLarge: return "File exceeds the 4 MiB limit."
        case .capacity: return "The library is full (1000 drafts)."
        case .missing: return "The draft no longer exists."
        case .conflict: return "The library changed in another window. Reopen before saving."
        }
    }
}
public struct Draft: Codable, Identifiable, Equatable {
    public var id: UUID
    public var title: String
    public var body: String
    public var updated: Date
    public init(id: UUID = UUID(), title: String, body: String, updated: Date = Date()) {
        self.id = id; self.title = title; self.body = body; self.updated = updated
    }
}
public struct DraftEntry: Codable, Hashable {
    public let title: String
    public let body: String
    public init(title: String, body: String) { self.title = title; self.body = body }
}
public struct DraftBackup: Codable {
    public let format: String
    public let drafts: [DraftEntry]
    public init(drafts: [DraftEntry]) { self.format = "nexus-drafts-v1"; self.drafts = drafts }
}
public struct DraftLibrary {
    public static let maxBytes = 4 * 1024 * 1024
    public static let capacity = 1000
    public static let maxTitle = 200
    public static let maxBody = 32768
    public private(set) var drafts: [Draft]
    private let file: URL
    private let vault: ActiveDraftVault?
    private var revision: Data?
    public var isEncrypted: Bool { vault != nil }

    public init(file: URL) throws {
        self.file = file
        self.vault = nil
        if FileManager.default.fileExists(atPath: file.path) {
            let data = try Self.read(file, limit: 40 * 1024 * 1024)
            drafts = try Self.decodeLibrary(data)
        } else { drafts = [] }
    }
    public init(encrypted vault: ActiveDraftVault) throws {
        self.file = vault.file
        self.vault = vault
        let (data, token) = try vault.read()
        self.drafts = try Self.decodeLibrary(data)
        self.revision = token
    }

    private static func decodeLibrary(_ data: Data) throws -> [Draft] {
        guard data.count <= ActiveDraftVault.maxPlain else { throw DraftError.tooLarge }
        let drafts = try JSONDecoder().decode([Draft].self, from: data)
        guard drafts.count <= capacity, Set(drafts.map(\.id)).count == drafts.count else { throw DraftError.invalid }
        for d in drafts { _ = try validated(d.title, d.body) }
        return drafts
    }

    public func migrate(to target: ActiveDraftVault) throws -> DraftLibrary {
        guard vault == nil, target.file.standardizedFileURL != file.standardizedFileURL else { throw DraftError.invalid }
        // A stale window must not publish an out-of-date migration.
        let current = try DraftLibrary(file: file)
        guard current.drafts == drafts else { throw DraftError.conflict }
        let data = try JSONEncoder().encode(drafts)
        _ = try Self.decodeLibrary(data)
        _ = try target.write(data, expected: nil)
        return try DraftLibrary(encrypted: target)
    }

    public static func read(_ url: URL, limit: Int) throws -> Data {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var data = Data()
        while let part = try handle.read(upToCount: 8192), !part.isEmpty {
            guard data.count + part.count <= limit else { throw DraftError.tooLarge }
            data.append(part)
        }
        return data
    }
    public static func validated(_ title: String, _ body: String) throws -> DraftEntry {
        let clean = title.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty, !body.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              title.utf16.count <= maxTitle, body.utf16.count <= maxBody,
              !title.contains("\0"), !body.contains("\0") else { throw DraftError.invalid }
        return DraftEntry(title: clean, body: body)
    }
    private mutating func commit(_ next: [Draft]) throws {
        guard next.count <= Self.capacity else { throw DraftError.capacity }
        let data = try JSONEncoder().encode(next)
        guard data.count <= ActiveDraftVault.maxPlain else { throw DraftError.tooLarge }
        if let vault {
            guard let revision else { throw DraftError.invalid }
            self.revision = try vault.write(data, expected: revision)
            drafts = next
            return
        }
        // Prevent older windows from continuing to write plaintext after migration.
        if FileManager.default.fileExists(atPath: ActiveDraftVault.fileForLegacy(file).path) {
            throw DraftError.conflict
        }
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        #else
        try data.write(to: file, options: .atomic)
        #endif
        drafts = next
    }
    @discardableResult public mutating func save(id: UUID? = nil, title: String, body: String) throws -> UUID {
        let entry = try Self.validated(title, body)
        var next = drafts
        let draft = Draft(id: id ?? UUID(), title: entry.title, body: entry.body)
        if let id {
            guard let i = next.firstIndex(where: { $0.id == id }) else { throw DraftError.missing }
            next[i] = draft
        } else { next.append(draft) }
        try commit(next)
        return draft.id
    }
    public mutating func remove(_ id: UUID) throws {
        guard drafts.contains(where: { $0.id == id }) else { throw DraftError.missing }
        try commit(drafts.filter { $0.id != id })
    }
    public func search(_ query: String, alphabetical: Bool = false) -> [Draft] {
        drafts.filter { query.isEmpty || $0.title.localizedStandardContains(query) || $0.body.localizedStandardContains(query) }
            .sorted { a,b in
                if alphabetical {
                    let comparison = a.title.localizedStandardCompare(b.title)
                    if comparison != .orderedSame { return comparison == .orderedAscending }
                } else if a.updated != b.updated { return a.updated > b.updated }
                return a.id.uuidString < b.id.uuidString
            }
    }
    public func backup() throws -> Data {
        let data = try JSONEncoder().encode(DraftBackup(drafts: drafts.map { DraftEntry(title: $0.title, body: $0.body) }))
        guard data.count <= Self.maxBytes else { throw DraftError.tooLarge }
        return data
    }
    public static func decodeBackup(_ data: Data) throws -> [DraftEntry] {
        guard data.count <= maxBytes else { throw DraftError.tooLarge }
        let backup = try JSONDecoder().decode(DraftBackup.self, from: data)
        guard backup.format == "nexus-drafts-v1", backup.drafts.count <= capacity else { throw DraftError.invalid }
        return try backup.drafts.map { try validated($0.title, $0.body) }
    }
    @discardableResult public mutating func restore(_ entries: [DraftEntry]) throws -> Int {
        guard entries.count <= Self.capacity else { throw DraftError.capacity }
        var next = drafts
        var seen = Set(next.map { DraftEntry(title: $0.title, body: $0.body) })
        for e in entries {
            let entry = try Self.validated(e.title, e.body)
            if seen.insert(entry).inserted { next.append(Draft(title: entry.title, body: entry.body)) }
        }
        let added = next.count - drafts.count
        try commit(next)
        return added
    }
}
