import SwiftUI

struct ProjectDraft: Decodable, Identifiable {
    let id, format, state, body, processing_state: String
    let selected_record_ids: [String]
    let uncertainties: [String]?
    let citations: [DraftCitation]?
    struct DraftCitation: Decodable {
        let source_version_id, paragraph_id, quote: String
    }
}

struct DraftOptions: Decodable {
    let items: [Choice]
    struct Choice: Decodable, Identifiable { let id, label, type: String }
}

struct DraftView: View {
    let client: WorkspaceClient
    let projectID: String
    @State private var selected: Set<String>
    @State private var options: [DraftOptions.Choice] = []
    @State private var draft: ProjectDraft?
    @State private var text: String
    @State private var format = "short"
    @State private var generate = false
    @State private var error: String?
    @State private var busy = false
    @State private var markdown: String?
    @State private var canGenerate = false

    init(client: WorkspaceClient, projectID: String, existing: ProjectDraft? = nil, selected: Set<String> = []) {
        self.client = client
        self.projectID = projectID
        _selected = State(initialValue: existing.map { Set($0.selected_record_ids) } ?? selected)
        _text = State(initialValue: existing?.body ?? "")
        _draft = State(initialValue: existing)
    }

    var body: some View {
        Form {
            if let error { Text(error).foregroundStyle(Color.rust) }
            if let draft {
                Section(draft.format.capitalized + " · " + draft.processing_state.replacingOccurrences(of: "_", with: " ")) {
                    if ["queued", "running", "retry_wait"].contains(draft.processing_state) {
                        Text("Saving your own changes stops generation for this draft.")
                    }
                    Button("Refresh saved version") { Task { await refresh(draft) } }
                        .disabled(draft.body != text)
                }
            } else {
                Picker("Format", selection: $format) {
                    Text("Short note").tag("short")
                    Text("Blog outline").tag("blog")
                    Text("YouTube outline").tag("youtube")
                    Text("Podcast outline").tag("podcast")
                }
                if canGenerate { Toggle("Generate with local AI", isOn: $generate) }
            }
            Section("Selected records (\(selected.count))") {
                ForEach(options.filter { draft == nil || selected.contains($0.id) }) { choice in
                    Toggle(isOn: Binding(get: { selected.contains(choice.id) }, set: { checked in
                        if checked { selected.insert(choice.id) } else { selected.remove(choice.id) }
                    })) {
                        VStack(alignment: .leading) {
                            Text(choice.label)
                            Text(choice.type.capitalized).font(.caption).foregroundStyle(Color.subdued)
                        }
                    }.disabled(draft != nil || (selected.count >= 30 && !selected.contains(choice.id)))
                }
                if options.isEmpty { Text("Link a source or save an outcome in this project first.") }
            }
            if !generate || draft != nil {
                Section("Your draft") {
                    TextEditor(text: $text).frame(minHeight: 220)
                }
            }
            if let draft {
                if let limits = draft.uncertainties, !limits.isEmpty {
                    Section("Questions to verify") {
                        ForEach(limits.indices, id: \.self) { Text(limits[$0]) }
                    }
                }
                if let quotes = draft.citations, !quotes.isEmpty {
                    Section("Citations") {
                        ForEach(quotes.indices, id: \.self) { i in
                            NavigationLink {
                                WorkspaceSourceView(client: client, id: quotes[i].source_version_id,
                                                    paragraphID: quotes[i].paragraph_id)
                            } label: { Text(quotes[i].paragraph_id + " · " + quotes[i].quote) }
                        }
                    }
                }
                Button("Save changes") { submit() }.disabled(text == draft.body || text.isEmpty)
                Button("Export saved Markdown") {
                    busy = true
                    Task {
                        defer { busy = false }
                        do {
                            let data = try await client.download("/api/drafts/"+draft.id+"/export")
                            markdown = String(decoding: data, as: UTF8.self)
                            error = nil
                        } catch { self.error = error.localizedDescription }
                    }
                }.disabled(text.isEmpty || text != draft.body)
                if let markdown { ShareLink("Share Markdown…", item: markdown) }
            } else {
                Button(generate ? "Generate draft" : "Save draft") { submit() }
                    .disabled(selected.isEmpty || !selected.isSubset(of: Set(options.map(\.id))) ||
                              (!generate && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty))
            }
        }
        .disabled(busy).scrollContentBackground(.hidden).background(Color.canvas)
        .navigationTitle("Sharing draft")
        .onChange(of: text) { markdown = nil }
        .task {
            do {
                let records: DraftOptions = try await client.get("/api/records?project_id="+projectID)
                options = records.items
                let status: WorkspaceStatus = try await client.get("/api/status")
                canGenerate = status.llm_mode == "ollama"
            } catch { self.error = error.localizedDescription }
        }
    }

    private func refresh(_ old: ProjectDraft) async {
        do {
            let saved: ProjectDraft = try await client.get("/api/drafts/"+old.id)
            guard text == old.body else { return }
            draft = saved
            text = saved.body
            error = nil
        } catch { self.error = error.localizedDescription }
    }

    private func submit() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let saved: ProjectDraft
                if let draft {
                    saved = try await client.patch("/api/drafts/"+draft.id, body: ["body": text])
                } else {
                    var payload: [String: Any] = ["project_id": projectID, "format": format,
                                                  "selected_record_ids": selected.sorted()]
                    if !generate { payload["body"] = text }
                    saved = try await client.post("/api/drafts", body: payload)
                }
                draft = saved
                text = saved.body
                error = nil
            } catch { self.error = error.localizedDescription }
        }
    }
}
