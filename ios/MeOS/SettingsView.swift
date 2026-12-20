import SwiftUI

struct Profile: Decodable {
    var goals, values, constraints, interests, timezone: String
    var time_budget, focus_limit, revision: Int
}

struct SettingsView: View {
    let client: WorkspaceClient
    let server: String
    let username: String
    let signOut: () throws -> Void
    let didChange: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var profile: Profile?
    @State private var services: WorkspaceStatus?
    @State private var error: String?
    @State private var saving = false

    var body: some View {
        Form {
            Section("Workspace") {
                Text(server).textSelection(.enabled)
                LabeledContent("Signed in as", value: username)
                Button("Sign out on this device", role: .destructive) {
                    do { try signOut(); dismiss() } catch { self.error = error.localizedDescription }
                }
                .disabled(saving)
            }
            if let error { Text(error).foregroundStyle(Color.rust) }
            if let profile = Binding($profile) {
                Section("Your direction") {
                    TextField("Goals", text: profile.goals, axis: .vertical)
                    TextField("What matters to you", text: profile.values, axis: .vertical)
                    TextField("Interests", text: profile.interests, axis: .vertical)
                    TextField("Constraints", text: profile.constraints, axis: .vertical)
                    TextField("Time zone", text: profile.timezone)
                        .autocorrectionDisabled()
                    TextField("Minutes per week", value: profile.time_budget, format: .number)
                    Stepper("Focus projects: \(profile.wrappedValue.focus_limit)", value: profile.focus_limit, in: 1...20)
                    Button(saving ? "Saving…" : "Save profile") {
                        saving = true
                        Task { await save(profile.wrappedValue) }
                    }
                }
                .disabled(saving)
            } else if error == nil { ProgressView() }
            else { Button("Retry") { Task { await load() } } }
            if let services {
                Section("Mac configuration") {
                    LabeledContent("Local AI", value: services.llm_mode == "disabled" ? "Off" : services.model ?? "Ollama")
                    LabeledContent("Inbox", value: services.inbox_configured ? "Configured" : "Off")
                    LabeledContent("Karakeep", value: services.karakeep_configured ? "Configured" : "Off")
                }
            }
        }
        .scrollContentBackground(.hidden).background(Color.canvas)
        .navigationTitle("Settings")
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("Close") { dismiss() }.disabled(saving)
            }
        }
        .interactiveDismissDisabled(saving)
        .task { await load() }
    }

    private func load() async {
        error = nil
        do {
            profile = try await client.get("/api/profile")
            services = try await client.get("/api/status")
        } catch { self.error = error.localizedDescription }
    }

    private func save(_ p: Profile) async {
        defer { saving = false }
        do {
            let _: Profile = try await client.patch("/api/profile", body: [
                "revision": p.revision, "goals": p.goals, "values": p.values, "interests": p.interests,
                "constraints": p.constraints, "timezone": p.timezone, "time_budget": p.time_budget,
                "focus_limit": p.focus_limit
            ])
            didChange()
            dismiss()
        } catch { self.error = error.localizedDescription }
    }
}
