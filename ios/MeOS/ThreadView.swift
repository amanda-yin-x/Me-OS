import SwiftUI

struct ThreadRecord: Decodable, Equatable {
    let id: String
    let title: String?
    let item_ids: [String]?
    let messages: [ThreadMessage]?
    let actions: [ThreadAction]?
    let jobs: [ThreadJob]?
}

struct ThreadMessage: Decodable, Identifiable, Equatable {
    let id: String
    let role: String
    let body: String
    let coverage: String?
    let citations: [ThreadCitation]?
    let uncertainties: [String]?
    let generation_state: String?
    let question_state: String?
    let understanding: String?
    let basis: String?
    let remaining_questions: String?
    var roleLabel: String {
        switch role {
        case "user": return "Your question"
        case "external_assistant": return "External assistant · manually imported"
        default: return "Local AI · check the cited evidence"
        }
    }
}

struct ThreadCitation: Decodable, Equatable {
    let source_version_id: String
    let paragraph_id: String
    let quote: String
}

struct ThreadAction: Decodable, Identifiable, Equatable {
    let id: String
    let description: String
    let minutes: Int
    let done_condition: String
    let state: String
}

struct ThreadJob: Decodable, Identifiable, Equatable {
    let id: String
    let state: String
    let kind: String
    let attempts: Int?
    let error: String?
}

struct ThreadSaved: Decodable { let id: String }
private struct ThreadExport: Identifiable { let id = UUID(); let url: URL }

struct ThreadView: View {
    let client: WorkspaceClient
    let id: String
    @State private var thread: ThreadRecord?
    @State private var question = ""
    @State private var sending = false
    @State private var refreshing = false
    @State private var actionBusy = false
    @State private var refreshError: String?
    @State private var sendError: String?
    @State private var actionError: String?
    @State private var externalAnswer = false
    @State private var understanding: ThreadMessage?
    @State private var exportFile: ThreadExport?
    @State private var saveNotice: String?
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        VStack(spacing: 0) {
            if let refreshError {
                HStack(alignment: .top) {
                    Text("Could not refresh: " + refreshError).font(.caption).foregroundStyle(Color.rust)
                    Spacer()
                    Button("Retry") { Task { await refresh() } }.disabled(refreshing)
                }.padding()
            }
            if let thread {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 24) {
                        Text(thread.title ?? "Conversation").font(.system(.title, design: .serif)).foregroundStyle(Color.ink).textSelection(.enabled)
                        if !(thread.item_ids ?? []).isEmpty {
                            DisclosureGroup("Selected sources (\((thread.item_ids ?? []).count))") {
                                ForEach(thread.item_ids ?? [], id: \.self) { itemID in
                                    NavigationLink("Open selected source") { ItemDetailView(client: client, id: itemID) }.padding(.vertical, 4)
                                }
                            }
                        }
                        if (thread.messages ?? []).isEmpty {
                            Text("Start with one question. Your wording will be saved before local AI processing.").foregroundStyle(Color.subdued)
                        }
                        ForEach(thread.messages ?? []) { message in
                            ThreadMessageRow(client: client, message: message) { understanding = message }.id(message.id)
                        }
                        if !(thread.actions ?? []).isEmpty {
                            DisclosureGroup("Actions you can choose") {
                                ForEach(thread.actions ?? []) { action in
                                    VStack(alignment: .leading, spacing: 8) {
                                        Text(action.description).font(.headline)
                                        Text("\(action.state.capitalized) · \(action.minutes) min").font(.caption).foregroundStyle(Color.subdued)
                                        Text("Done when: " + action.done_condition).font(.subheadline)
                                        HStack {
                                            if ["proposed", "paused"].contains(action.state) { Button("Accept") { Task { await changeAction(action.id, state: "accepted") } } }
                                            if action.state == "accepted" {
                                                Button("Mark done") { Task { await changeAction(action.id, state: "done") } }
                                                Button("Pause") { Task { await changeAction(action.id, state: "paused") } }
                                            }
                                        }.disabled(actionBusy)
                                    }.padding(.vertical, 8)
                                }
                            }
                        }
                        jobSection(thread.jobs ?? [])
                        if let actionError { Text(actionError).foregroundStyle(Color.rust) }
                    }.padding()
                }.refreshable { await refresh() }
            } else if refreshError == nil {
                Spacer(); ProgressView("Loading conversation…"); Spacer()
            } else { Spacer() }
        }
        .background(Color.canvas)
        .navigationTitle("Conversation")
        .safeAreaInset(edge: .bottom, spacing: 0) { composer }
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Menu {
                    Button("Paste external answer") { externalAnswer = true }
                    Button("Refresh conversation") { Task { await refresh() } }
                    Button("Export selected context") { Task { await exportContext() } }
                } label: { Image(systemName: "ellipsis.circle").accessibilityLabel("Conversation options") }
            }
        }
        .task(id: id) {
            await refresh()
            // Serial polling, cancelled with this screen; editor state is never replaced.
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(5)) } catch { break }
                if scenePhase == .active && !externalAnswer && understanding == nil { await refresh() }
            }
        }
        .sheet(isPresented: $externalAnswer) {
            ThreadExternalEditor(client: client, threadID: id) { Task { await refresh() } }
        }
        .sheet(item: $understanding) { message in
            ThreadUnderstandingEditor(client: client, message: message) { Task { await refresh() } }
        }
        .sheet(item: $exportFile) { file in
            NavigationStack {
                VStack(alignment: .leading, spacing: 20) {
                    Text("Selected context pack").font(.title2)
                    Text("Includes this conversation, its selected sources and project context. Choose where to save or share it.").foregroundStyle(Color.subdued)
                    ShareLink("Save or share Markdown", item: file.url)
                }.padding()
                    .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close") { exportFile = nil } } }
            }.onDisappear { try? FileManager.default.removeItem(at: file.url.deletingLastPathComponent()) }
        }
    }

    private var composer: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let sendError { Text(sendError).font(.caption).foregroundStyle(Color.rust).textSelection(.enabled) }
            if let saveNotice { Text(saveNotice).font(.caption).foregroundStyle(Color.subdued) }
            TextField("Your question", text: $question, axis: .vertical)
                .lineLimit(2...6).textFieldStyle(.roundedBorder).accessibilityLabel("Your unsent question")
            HStack {
                Text("Saved before local AI processing").font(.caption).foregroundStyle(Color.subdued)
                Spacer()
                Button(sending ? "Saving…" : "Save question") { Task { await send() } }
                    .buttonStyle(.borderedProminent)
                    .disabled(sending || question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || question.count > 100_000 || thread == nil)
            }
        }.padding().background(Color.canvas)
    }

    @ViewBuilder private func jobSection(_ jobs: [ThreadJob]) -> some View {
        let problems = jobs.filter { ["failed", "retry_wait"].contains($0.state) }
        if !problems.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("Processing needs attention").font(.headline)
                ForEach(problems) { job in
                    VStack(alignment: .leading, spacing: 6) {
                        Text("\(job.kind) · \(job.state.replacingOccurrences(of: "_", with: " "))").font(.caption)
                        if let error = job.error { Text(error).font(.caption).foregroundStyle(Color.rust).textSelection(.enabled) }
                        Button("Retry processing") { Task { await retryJob(job.id) } }.disabled(actionBusy)
                    }
                }
            }
        }
        if jobs.contains(where: { ["queued", "running"].contains($0.state) }) {
            Label("Local processing in progress", systemImage: "clock").font(.caption).foregroundStyle(Color.subdued)
        }
    }

    @MainActor private func refresh() async {
        guard !refreshing else { return }
        refreshing = true; defer { refreshing = false }
        do {
            let fresh: ThreadRecord = try await client.get("/api/threads/" + id)
            guard !Task.isCancelled else { return }
            if thread != fresh { thread = fresh }
            refreshError = nil
        } catch { if !Task.isCancelled { refreshError = error.localizedDescription } }
    }
    @MainActor private func send() async {
        guard !sending, !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        let submitted = question
        sending = true; sendError = nil; saveNotice = nil
        defer { sending = false }
        do {
            let _: ThreadSaved = try await client.post("/api/threads/" + id + "/messages", body: ["body": submitted, "role": "user"])
            if question == submitted { question = "" }
            saveNotice = "Question saved. Local AI may be disabled or still processing."
            await refresh()
        } catch {
            sendError = "Could not confirm saving: \(error.localizedDescription). Your text is still here. Refresh the conversation before resending if the connection was interrupted."
        }
    }
    @MainActor private func changeAction(_ actionID: String, state: String) async {
        actionBusy = true; defer { actionBusy = false }
        do { let _: ThreadSaved = try await client.patch("/api/actions/" + actionID, body: ["state": state]); actionError = nil; await refresh() }
        catch { actionError = error.localizedDescription }
    }
    @MainActor private func retryJob(_ jobID: String) async {
        actionBusy = true; defer { actionBusy = false }
        do { let _: ThreadSaved = try await client.post("/api/jobs/" + jobID + "/retry", body: [:]); actionError = nil; await refresh() }
        catch { actionError = error.localizedDescription }
    }
    @MainActor private func exportContext() async {
        do {
            let data = try await client.download("/api/threads/" + id + "/context")
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let url = folder.appendingPathComponent("context-pack.md")
            try data.write(to: url, options: .atomic)
            exportFile = ThreadExport(url: url); actionError = nil
        } catch { actionError = error.localizedDescription }
    }
}

private struct ThreadMessageRow: View {
    let client: WorkspaceClient
    let message: ThreadMessage
    let editUnderstanding: () -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Divider()
            Text(message.roleLabel).font(.caption.weight(.semibold)).foregroundStyle(Color.subdued)
            Text(message.body).textSelection(.enabled).foregroundStyle(Color.ink)
            if let coverage = message.coverage { Text("Coverage: " + coverage.replacingOccurrences(of: "_", with: " ")).font(.caption).foregroundStyle(Color.subdued) }
            ForEach(Array((message.citations ?? []).enumerated()), id: \.offset) { offset, citation in
                NavigationLink {
                    WorkspaceSourceView(client: client, id: citation.source_version_id, paragraphID: citation.paragraph_id)
                } label: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("[\(offset + 1)] \(citation.paragraph_id) · Inspect saved evidence").font(.caption.weight(.semibold))
                        Text("“" + citation.quote + "”").font(.subheadline).multilineTextAlignment(.leading)
                    }.foregroundStyle(Color.ocean)
                }.buttonStyle(.plain)
            }
            if let unknowns = message.uncertainties, !unknowns.isEmpty {
                Text("Unconfirmed: " + unknowns.joined(separator: "\n")).font(.subheadline).foregroundStyle(Color.rust).textSelection(.enabled)
            }
            if let understanding = message.understanding, !understanding.isEmpty { Text("Your understanding: " + understanding).font(.subheadline).textSelection(.enabled) }
            if let basis = message.basis, !basis.isEmpty { Text("Checked against: " + basis).font(.subheadline).textSelection(.enabled) }
            if let remaining = message.remaining_questions, !remaining.isEmpty { Text("Still open: " + remaining).font(.subheadline).textSelection(.enabled) }
            if message.role == "user" {
                if let state = message.generation_state, state == "ai_disabled" { Text("Local AI is disabled. This question is saved.").font(.caption).foregroundStyle(Color.subdued) }
                Button("Understanding · \((message.question_state ?? "open").capitalized)", action: editUnderstanding).font(.subheadline)
            }
        }
    }
}

private struct ThreadExternalEditor: View {
    let client: WorkspaceClient
    let threadID: String
    let saved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var bodyText = ""
    @State private var saving = false
    @State private var error: String?
    var body: some View {
        NavigationStack {
            Form {
                Section("Paste the answer or summary") { TextEditor(text: $bodyText).frame(minHeight: 250).accessibilityLabel("External answer") }
                Text("Saved as a manually imported external answer. No other assistant history is synchronized.").font(.caption)
                if let error { Text(error).foregroundStyle(Color.rust) }
            }.disabled(saving).navigationTitle("External answer")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(saving) }
                    ToolbarItem(placement: .confirmationAction) { Button("Save") { Task { await save() } }.disabled(saving || bodyText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || bodyText.count > 100_000) }
                }.interactiveDismissDisabled(saving)
        }
    }
    @MainActor private func save() async {
        saving = true; defer { saving = false }
        do { let _: ThreadSaved = try await client.post("/api/threads/" + threadID + "/messages", body: ["body": bodyText, "role": "external_assistant"]); saved(); dismiss() }
        catch { self.error = error.localizedDescription }
    }
}

private struct ThreadUnderstandingEditor: View {
    let client: WorkspaceClient
    let message: ThreadMessage
    let saved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var state: String
    @State private var understanding: String
    @State private var basis: String
    @State private var remaining: String
    @State private var saving = false
    @State private var error: String?
    init(client: WorkspaceClient, message: ThreadMessage, saved: @escaping () -> Void) {
        self.client = client; self.message = message; self.saved = saved
        _state = State(initialValue: message.question_state ?? "open")
        _understanding = State(initialValue: message.understanding ?? "")
        _basis = State(initialValue: message.basis ?? "")
        _remaining = State(initialValue: message.remaining_questions ?? "")
    }
    var body: some View {
        NavigationStack {
            Form {
                Picker("Question status", selection: $state) { ForEach(["open", "discussed", "checked", "parked"], id: \.self) { Text($0.capitalized).tag($0) } }
                Section("Your understanding") { TextEditor(text: $understanding).frame(minHeight: 110) }
                Section("What did you check against?") { TextEditor(text: $basis).frame(minHeight: 110); Text("Required for Checked: an explanation, experiment, artifact or judgment.").font(.caption) }
                Section("Unresolved questions") { TextEditor(text: $remaining).frame(minHeight: 100) }
                if let error { Text(error).foregroundStyle(Color.rust) }
            }.disabled(saving).navigationTitle("Your understanding")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(saving) }
                    ToolbarItem(placement: .confirmationAction) { Button("Save") { Task { await save() } }.disabled(saving || (state == "checked" && basis.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)) }
                }.interactiveDismissDisabled(saving)
        }
    }
    @MainActor private func save() async {
        saving = true; defer { saving = false }
        do { let _: ThreadSaved = try await client.patch("/api/messages/" + message.id, body: ["question_state": state, "understanding": understanding, "basis": basis, "remaining_questions": remaining]); saved(); dismiss() }
        catch { self.error = error.localizedDescription }
    }
}
