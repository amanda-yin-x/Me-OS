import Foundation

/// A single-origin client for the existing workspace account.
/// Authentication is preemptive HTTP Basic over HTTPS. No cookies, cache,
/// credential storage, redirect following, or response logging is enabled.
struct WorkspaceClient: Sendable {
    private let origin: URL
    private let authorization: String
    private let transport: WorkspaceTransport

    init(server: String, username: String, password: String) throws {
        guard !server.isEmpty,
              !server.unicodeScalars.contains(where: { CharacterSet.whitespacesAndNewlines.union(.controlCharacters).contains($0) }),
              let components = URLComponents(string: server),
              let scheme = components.scheme?.lowercased(),
              let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil,
              components.query == nil, components.fragment == nil,
              components.percentEncodedPath.isEmpty || components.percentEncodedPath == "/",
              components.port == nil || (1...65535).contains(components.port!),
              let url = components.url else {
            throw WorkspaceClientError.invalidServer
        }

        var permitted = scheme == "https"
        #if DEBUG
        // Explicit numeric loopback only: no hostname or DNS-based exception.
        let numericHost = host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        if scheme == "http" && (numericHost == "127.0.0.1" || numericHost == "::1") {
            permitted = true
        }
        #endif
        guard permitted else { throw WorkspaceClientError.httpsRequired }
        guard !username.isEmpty, !password.isEmpty, !username.contains(":"),
              !username.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else {
            throw WorkspaceClientError.invalidCredentials
        }

        self.origin = url
        self.authorization = "Basic " + Data((username + ":" + password).utf8).base64EncodedString()
        self.transport = WorkspaceTransport()
    }

    func get<T: Decodable>(_ path: String) async throws -> T {
        try await decode(perform(path: path, method: "GET"))
    }

    func post<T: Decodable>(
        _ path: String,
        body: [String: Any],
        idempotencyKey: String? = nil
    ) async throws -> T {
        let encoded = try jsonBody(body)
        return try await decode(perform(path: path, method: "POST", body: encoded,
                                        contentType: "application/json; charset=utf-8",
                                        idempotencyKey: idempotencyKey))
    }

    func patch<T: Decodable>(_ path: String, body: [String: Any]) async throws -> T {
        let encoded = try jsonBody(body)
        return try await decode(perform(path: path, method: "PATCH", body: encoded,
                                        contentType: "application/json; charset=utf-8"))
    }

    /// Downloads authenticated attachment contents or Markdown/JSON exports.
    func download(_ path: String) async throws -> Data {
        try await perform(path: path, method: "GET", accept: "*/*")
    }

    /// Sends a real file to the workspace's atomic item-and-attachment endpoint.
    /// Reuse the same idempotency key and bytes when retrying an uncertain save.
    func upload<T: Decodable>(
        fields: [String: String],
        filename: String,
        mimeType: String,
        data: Data,
        idempotencyKey: String
    ) async throws -> T {
        let allowedFields: Set<String> = [
            "original_text", "original_url", "user_note", "capture_instruction", "title", "kind"
        ]
        guard Set(fields.keys).isSubset(of: allowedFields),
              !filename.isEmpty, filename.utf8.count <= 255,
              filename != ".", filename != "..",
              !filename.contains("/"), !filename.contains("\\"),
              !filename.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }),
              mimeType.range(of: #"\A[A-Za-z0-9!#$&^_.+\-]+/[A-Za-z0-9!#$&^_.+\-]+\z"#,
                             options: .regularExpression) != nil else {
            throw WorkspaceClientError.invalidUpload
        }
        guard data.count <= 25 * 1024 * 1024 else { throw WorkspaceClientError.tooLarge }
        try validateIdempotencyKey(idempotencyKey)

        var boundary = "MeOS-" + UUID().uuidString
        while data.range(of: Data(boundary.utf8)) != nil || fields.values.contains(where: { $0.contains(boundary) }) {
            boundary = "MeOS-" + UUID().uuidString
        }
        var multipart = Data()
        for key in fields.keys.sorted() {
            multipart.append(contentsOf: "--\(boundary)\r\n".utf8)
            multipart.append(contentsOf: "Content-Disposition: form-data; name=\"\(key)\"\r\n\r\n".utf8)
            multipart.append(contentsOf: fields[key]!.utf8)
            multipart.append(contentsOf: "\r\n".utf8)
        }
        let quotedName = filename.replacingOccurrences(of: "\"", with: "\\\"")
        multipart.append(contentsOf: "--\(boundary)\r\n".utf8)
        multipart.append(contentsOf: "Content-Disposition: form-data; name=\"file\"; filename=\"\(quotedName)\"\r\n".utf8)
        multipart.append(contentsOf: "Content-Type: \(mimeType)\r\n\r\n".utf8)
        multipart.append(data)
        multipart.append(contentsOf: "\r\n--\(boundary)--\r\n".utf8)
        guard multipart.count <= 27_000_000 else { throw WorkspaceClientError.tooLarge }

        return try await decode(perform(path: "/api/items/upload", method: "POST", body: multipart,
                                        contentType: "multipart/form-data; boundary=\(boundary)",
                                        idempotencyKey: idempotencyKey))
    }

    private func jsonBody(_ body: [String: Any]) throws -> Data {
        guard JSONSerialization.isValidJSONObject(body) else { throw WorkspaceClientError.invalidBody }
        do {
            return try JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        } catch {
            throw WorkspaceClientError.invalidBody
        }
    }

    private func requestURL(for path: String) throws -> URL {
        guard path.hasPrefix("/api/"), !path.contains("\\"),
              !path.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }),
              let relative = URLComponents(string: path),
              relative.scheme == nil, relative.host == nil,
              relative.user == nil, relative.password == nil,
              relative.fragment == nil,
              relative.path.hasPrefix("/api/"), !relative.path.contains("\\"),
              !relative.path.split(separator: "/", omittingEmptySubsequences: false).contains(where: { $0 == "." || $0 == ".." }),
              var target = URLComponents(url: origin, resolvingAgainstBaseURL: false) else {
            throw WorkspaceClientError.invalidPath
        }
        // Construct from the trusted origin, never URL-relative resolution.
        // URLComponents preserves escaped query values, and percent-encodes
        // Unicode/space characters without changing the query's delimiters.
        target.percentEncodedPath = relative.percentEncodedPath
        target.percentEncodedQuery = relative.percentEncodedQuery
        guard let url = target.url, sameOrigin(url) else { throw WorkspaceClientError.invalidPath }
        return url
    }

    private func sameOrigin(_ url: URL) -> Bool {
        func effectivePort(_ url: URL) -> Int { url.port ?? (url.scheme?.lowercased() == "https" ? 443 : 80) }
        return url.scheme?.lowercased() == origin.scheme?.lowercased()
            && url.host?.lowercased() == origin.host?.lowercased()
            && effectivePort(url) == effectivePort(origin)
            && url.user == nil && url.password == nil
    }

    private func validateIdempotencyKey(_ key: String) throws {
        guard !key.isEmpty, key.utf8.count <= 255,
              key.unicodeScalars.allSatisfy({ (33...126).contains(Int($0.value)) }) else {
            throw WorkspaceClientError.invalidIdempotencyKey
        }
    }

    private func perform(
        path: String,
        method: String,
        body: Data? = nil,
        contentType: String? = nil,
        idempotencyKey: String? = nil,
        accept: String = "application/json"
    ) async throws -> Data {
        var request = URLRequest(url: try requestURL(for: path), cachePolicy: .reloadIgnoringLocalCacheData,
                                 timeoutInterval: 30)
        request.httpMethod = method
        request.httpBody = body
        request.httpShouldHandleCookies = false
        request.setValue(authorization, forHTTPHeaderField: "Authorization")
        request.setValue(accept, forHTTPHeaderField: "Accept")
        if let contentType { request.setValue(contentType, forHTTPHeaderField: "Content-Type") }
        if let idempotencyKey {
            try validateIdempotencyKey(idempotencyKey)
            request.setValue(idempotencyKey, forHTTPHeaderField: "Idempotency-Key")
        }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await transport.session.data(for: request)
        } catch is CancellationError {
            throw CancellationError()
        } catch let error as URLError {
            switch error.code {
            case .cancelled: throw CancellationError()
            case .timedOut: throw WorkspaceClientError.timedOut
            case .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
                 .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid:
                throw WorkspaceClientError.secureConnectionFailed
            case .userAuthenticationRequired: throw WorkspaceClientError.unauthorized
            case .httpTooManyRedirects: throw WorkspaceClientError.redirectBlocked
            default: throw WorkspaceClientError.unavailable
            }
        } catch {
            throw WorkspaceClientError.unavailable
        }

        guard let http = response as? HTTPURLResponse,
              let responseURL = http.url, sameOrigin(responseURL) else {
            throw WorkspaceClientError.unexpectedResponse
        }
        if (300...399).contains(http.statusCode) { throw WorkspaceClientError.redirectBlocked }
        guard (200...299).contains(http.statusCode) else {
            let detail = (try? JSONDecoder().decode(WorkspaceErrorEnvelope.self, from: data))?.error.message
            let message = detail.flatMap { $0.isEmpty ? nil : String($0.prefix(600)) }
            switch http.statusCode {
            case 401: throw WorkspaceClientError.unauthorized
            case 403: throw WorkspaceClientError.forbidden
            case 404: throw WorkspaceClientError.notFound
            case 409: throw WorkspaceClientError.conflict(message)
            case 400, 422: throw WorkspaceClientError.validation(message)
            case 413: throw WorkspaceClientError.tooLarge
            case 429: throw WorkspaceClientError.rateLimited
            default: throw WorkspaceClientError.server(http.statusCode)
            }
        }
        return data
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .useDefaultKeys
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw WorkspaceClientError.unexpectedResponse
        }
    }
}

struct WorkspaceErrorEnvelope: Decodable {
    struct Detail: Decodable { let message: String }
    let error: Detail
}

private final class WorkspaceRedirectPolicy: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        // Reject same-origin redirects too. Credentials never accompany a
        // redirected request, and a proxy login page cannot masquerade as API data.
        completionHandler(nil)
    }
}

private final class WorkspaceTransport: @unchecked Sendable {
    let session: URLSession

    init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.urlCredentialStorage = nil
        configuration.waitsForConnectivity = false
        configuration.timeoutIntervalForRequest = 30
        configuration.timeoutIntervalForResource = 120
        session = URLSession(configuration: configuration, delegate: WorkspaceRedirectPolicy(), delegateQueue: nil)
    }

    deinit { session.invalidateAndCancel() }
}

enum WorkspaceClientError: LocalizedError {
    case invalidServer, httpsRequired, invalidCredentials, invalidPath, invalidBody
    case invalidIdempotencyKey, invalidUpload, unauthorized, forbidden, notFound
    case conflict(String?), validation(String?), tooLarge, rateLimited, redirectBlocked
    case timedOut, unavailable, secureConnectionFailed, unexpectedResponse, server(Int)

    var errorDescription: String? {
        switch self {
        case .invalidServer: return "Enter only your workspace HTTPS address, without a path, query, fragment, or username."
        case .httpsRequired: return "Use the private HTTPS address from Tailscale Serve. Cleartext connections are not allowed."
        case .invalidCredentials: return "Enter your workspace username and password. A username cannot contain a colon."
        case .invalidPath: return "This request is not a valid workspace API path."
        case .invalidBody: return "The request could not be encoded. Check the entered values and try again."
        case .invalidIdempotencyKey: return "The capture retry identifier is invalid. Keep your original and create a new capture."
        case .invalidUpload: return "The attachment name, type, or capture fields are invalid. Keep the original file and try again."
        case .unauthorized: return "Your workspace login was not accepted. Check the username and password in connection settings."
        case .forbidden: return "The workspace refused this request. Check your private connection and account access."
        case .notFound: return "This record or workspace endpoint could not be found."
        case .conflict(let detail): return detail ?? "The record changed or a retry identifier was reused. Reload before trying again."
        case .validation(let detail): return detail ?? "The workspace could not accept these values. Review them and try again."
        case .tooLarge: return "The attachment or complete capture is too large. Files must be at most 25 MiB; the complete upload must be under 27 MB."
        case .rateLimited: return "The workspace is receiving too many requests. Wait briefly and try again."
        case .redirectBlocked: return "The address redirected this request. Enter the final private workspace address directly."
        case .timedOut: return "The workspace took too long to respond. Check that your Mac is awake and connected, then retry the same capture."
        case .unavailable: return "The workspace could not be reached. Check that your Mac and private connection are online."
        case .secureConnectionFailed: return "A trusted HTTPS connection could not be established. Check the private address and certificate."
        case .unexpectedResponse: return "The server returned an unexpected response. Confirm that this is your Me-OS workspace address."
        case .server(let status): return "The workspace could not finish the request (HTTP \(status)). Saved records remain on your Mac."
        }
    }
}
