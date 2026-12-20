import Foundation
import Security

/// One workspace account, stored only in this app's local Keychain access group.
/// This-device-only storage deliberately does not sync passwords through iCloud.
struct WorkspaceCredentials: Codable, Sendable {
    var server: String
    var username: String
    var password: String

    init(server: String, username: String, password: String) {
        self.server = server
        self.username = username
        self.password = password
    }

    private static let service = "com.me-os.workspace.credentials"
    private static let account = "primary-workspace"

    private static var query: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrSynchronizable as String: false
        ]
    }

    static func load() throws -> WorkspaceCredentials? {
        var lookup = query
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        lookup[kSecReturnData as String] = true
        var result: CFTypeRef?
        let status = SecItemCopyMatching(lookup as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw WorkspaceCredentialError.keychain(status) }
        guard let data = result as? Data else { throw WorkspaceCredentialError.unreadable }
        do {
            return try JSONDecoder().decode(WorkspaceCredentials.self, from: data)
        } catch {
            // Do not silently delete credentials or expose their decoded content.
            throw WorkspaceCredentialError.unreadable
        }
    }

    func save() throws {
        let data: Data
        do {
            data = try JSONEncoder().encode(self)
        } catch {
            throw WorkspaceCredentialError.unreadable
        }
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        ]
        var status = SecItemUpdate(Self.query as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            var addition = Self.query
            attributes.forEach { addition[$0.key] = $0.value }
            status = SecItemAdd(addition as CFDictionary, nil)
            // A concurrent first save may have added this same singleton entry.
            if status == errSecDuplicateItem {
                status = SecItemUpdate(Self.query as CFDictionary, attributes as CFDictionary)
            }
        }
        guard status == errSecSuccess else { throw WorkspaceCredentialError.keychain(status) }
    }

    static func clear() throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw WorkspaceCredentialError.keychain(status)
        }
    }
}

enum WorkspaceCredentialError: LocalizedError {
    case unreadable
    case keychain(OSStatus)

    var errorDescription: String? {
        switch self {
        case .unreadable:
            return "The saved workspace login could not be read. Reconnect with your username and password to replace it."
        case .keychain(let status):
            switch status {
            case errSecInteractionNotAllowed:
                return "Unlock your device before accessing the saved workspace login."
            case errSecAuthFailed, errSecUserCanceled:
                return "Access to the saved workspace login was not granted. Try again after unlocking your device."
            default:
                return "The device could not access secure login storage (Keychain error \(status)). Your password was not stored elsewhere."
            }
        }
    }
}
