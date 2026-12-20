import SwiftUI

extension Color {
    static let canvas = Color(red: 248/255, green: 246/255, blue: 239/255)
    static let ink = Color(red: 21/255, green: 47/255, blue: 59/255)
    static let ocean = Color(red: 23/255, green: 63/255, blue: 83/255)
    static let rust = Color(red: 157/255, green: 63/255, blue: 38/255)
    static let subdued = Color(red: 83/255, green: 100/255, blue: 106/255)
}

struct WorkspaceStatus: Decodable {
    let llm_mode: String
    let model: String?
    let inbox_configured: Bool
    let karakeep_configured: Bool
}

struct SavedID: Decodable { let id: String }

#if !MEOS_CHECK
@main
#endif
struct MeOSApp: App {
    @State private var client: WorkspaceClient?
    @State private var credentials: WorkspaceCredentials?
    @State private var keychainError: String?
    @State private var restored = false

    var body: some Scene {
        WindowGroup {
            Group {
                if !restored {
                    ProgressView("Opening Me-OS…")
                } else if let client, let credentials {
                    WorkspaceTabs(client: client, server: credentials.server, username: credentials.username) {
                        try WorkspaceCredentials.clear()
                        self.client = nil
                        self.credentials = nil
                    }
                } else {
                    ConnectionView(error: keychainError) { account, connection in
                        try account.save()
                        credentials = account
                        client = connection
                    }
                }
            }
            .task {
                guard !restored else { return }
                defer { restored = true }
                do {
                    if let saved = try WorkspaceCredentials.load() {
                        client = try WorkspaceClient(server: saved.server, username: saved.username, password: saved.password)
                        credentials = saved
                    }
                } catch {
                    keychainError = "Couldn’t open your saved login. Sign in again."
                }
            }
            .tint(.ocean)
            .preferredColorScheme(.light)
        }
    }
}

private struct ConnectionView: View {
    @State var error: String?
    let connect: (WorkspaceCredentials, WorkspaceClient) throws -> Void
    @State private var server = ""
    @State private var username = ""
    @State private var password = ""
    @State private var connecting = false

    init(error: String?, connect: @escaping (WorkspaceCredentials, WorkspaceClient) throws -> Void) {
        _error = State(initialValue: error)
        self.connect = connect
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                HStack {
                    Image("Mark").resizable().frame(width: 38, height: 38).accessibilityHidden(true)
                    Text("Me-OS").font(.system(.title, design: .serif, weight: .bold))
                }
                Image("Shore").resizable().scaledToFit().frame(maxWidth: 270)
                    .frame(maxWidth: .infinity).accessibilityHidden(true)
                Text("Connect to your workspace").font(.system(.largeTitle, design: .serif))
                Text("Use the private HTTPS address of your Mac and the same login you use on the web.")
                    .foregroundStyle(Color.subdued)
                Group {
                    TextField("https://your-mac.example", text: $server)
                        .textContentType(.URL).accessibilityLabel("Private workspace address")
                        #if os(iOS)
                        .keyboardType(.URL)
                        #endif
                    TextField("Workspace username", text: $username).textContentType(.username)
                    SecureField("Workspace password", text: $password).textContentType(.password)
                }
                .textFieldStyle(.roundedBorder)
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                if let error { Text(error).foregroundStyle(Color.rust) }
                Button {
                    connecting = true
                    Task { await signIn() }
                } label: {
                    Text(connecting ? "Connecting…" : "Connect").frame(maxWidth: .infinity)
                }
                .foregroundStyle(.white).buttonStyle(.borderedProminent).controlSize(.large)
                .disabled(connecting || server.isEmpty || username.isEmpty || password.isEmpty)
                Text("Your login stays in Keychain on this device. Your Mac must be awake and reachable.")
                    .font(.footnote).foregroundStyle(Color.subdued)
            }
            .foregroundStyle(Color.ink)
            .padding(24).frame(maxWidth: 540)
        }
        .frame(maxWidth: .infinity).background(Color.canvas)
    }

    private func signIn() async {
        defer { connecting = false }
        do {
            let account = WorkspaceCredentials(server: server.trimmingCharacters(in: .whitespacesAndNewlines),
                                               username: username, password: password)
            let connection = try WorkspaceClient(server: account.server, username: account.username, password: account.password)
            let _: WorkspaceStatus = try await connection.get("/api/status")
            try connect(account, connection)
            password = ""
        } catch { self.error = error.localizedDescription }
    }
}

private enum WorkspaceSheet: String, Identifiable {
    case settings, capture
    var id: Self { self }
}

private struct WorkspaceTabs: View {
    let client: WorkspaceClient
    let server: String
    let username: String
    let signOut: () throws -> Void
    @State private var sheet: WorkspaceSheet?
    @State private var refresh = UUID()

    var body: some View {
        TabView {
            NavigationStack {
                TodayView(client: client, refreshID: refresh).toolbar { controls }
            }.tabItem { Label("Today", systemImage: "sun.horizon") }
            NavigationStack {
                LibraryView(client: client, refreshID: refresh).toolbar { controls }
            }.tabItem { Label("Library", systemImage: "books.vertical") }
            NavigationStack {
                ProjectsView(client: client, refreshID: refresh).toolbar { controls }
            }.tabItem { Label("Projects", systemImage: "folder") }
        }
        .sheet(item: $sheet) { requested in
            NavigationStack {
                switch requested {
                case .capture:
                    CaptureView(client: client) {
                        refresh = UUID()
                    }
                case .settings:
                    SettingsView(client: client, server: server, username: username, signOut: signOut) {
                        refresh = UUID()
                    }
                }
            }
        }
    }

    @ToolbarContentBuilder private var controls: some ToolbarContent {
        ToolbarItem(placement: .automatic) {
            Button { sheet = .capture } label: { Label("Capture", systemImage: "plus") }
        }
        ToolbarItem(placement: .automatic) {
            Button { sheet = .settings } label: { Label("Settings", systemImage: "slider.horizontal.3") }
        }
    }
}
