import SwiftUI
#if os(iOS)
import QuickLook
#endif

struct LibraryPage: Decodable {
    let items: [LibraryItem]
    let total: Int
    let page: Int
    let page_size: Int
}

struct LibraryItem: Decodable, Identifiable {
    let id: String
    let title: String?
    let kind: String?
    let project_ids: [String]?
    let original_text: String?
    let original_url: String?
    let user_note: String?
    let corrected_text: String?
    let capture_instruction: String?
    let input_method: String?
    let content_coverage: String?
    let processing_state: String?
    let retrieval_error: String?
    let summary: String?
    let source_versions: [LibrarySource]?
    let attachments: [LibraryAttachment]?
    let threads: [LibraryThread]?
    let jobs: [LibraryJob]?
    var displayTitle: String {
        [title, original_text, original_url].compactMap { $0 }.first { !$0.isEmpty }.map { String($0.prefix(150)) } ?? "Saved attachment"
    }
}

struct LibraryThread: Decodable, Identifiable {
    let id: String
    let title: String?
}

struct LibraryJob: Decodable, Identifiable {
    let id: String
    let state: String
    let error: String?
}

struct LibraryAttachment: Decodable, Identifiable {
    let id: String
    let filename: String?
    let size: Int?
}

struct LibrarySource: Decodable, Identifiable {
    let id: String
    let coverage: String?
    let url: String?
    let text: String?
    let paragraphs: [LibraryParagraph]?
}

struct LibraryParagraph: Decodable, Identifiable {
    let id: String
    let text: String
}

struct LibrarySaved: Decodable { let id: String }
private struct LibraryLocalFile: Identifiable { let id = UUID(); let url: URL }

struct LibraryView: View {
    let client: WorkspaceClient
    var refreshID: UUID? = nil
    @State private var search = ""
    @State private var kind = ""
    @State private var page = 1
    @State private var result: LibraryPage?
    @State private var loading = false
    @State private var error: String?
    @State private var requestID = UUID()

    var body: some View {
        List {
            Picker("Kind", selection: $kind) {
                Text("All kinds").tag("")
                ForEach(["paper", "repo", "opportunity", "product", "idea", "note"], id: \.self) { Text($0.capitalized).tag($0) }
            }
            if let error {
                Section { Text(error).foregroundStyle(Color.rust); Button("Retry") { Task { await load() } } }
            }
            if loading { ProgressView("Loading library…") }
            if let result {
                if result.items.isEmpty && !loading {
                    ContentUnavailableView(search.isEmpty && kind.isEmpty ? "Your library starts here" : "No matches", systemImage: "books.vertical", description: Text("Use Capture to save a note or link. Search works with Chinese and English."))
                }
                ForEach(result.items) { item in
                    NavigationLink { ItemDetailView(client: client, id: item.id) } label: {
                        VStack(alignment: .leading, spacing: 7) {
                            Text(item.displayTitle).font(.headline).foregroundStyle(Color.ink).lineLimit(3)
                            if let note = item.user_note, !note.isEmpty, note != item.displayTitle {
                                Text(note).lineLimit(2).foregroundStyle(Color.subdued)
                            }
                            Text((item.kind ?? "note").capitalized).font(.caption).foregroundStyle(Color.subdued)
                            if let problem = item.retrieval_error, !problem.isEmpty {
                                Text("Source unavailable · original saved").font(.caption).foregroundStyle(Color.rust)
                            } else if ["failed", "retry_wait"].contains(item.processing_state ?? "") {
                                Text("Processing needs attention").font(.caption).foregroundStyle(Color.rust)
                            }
                        }.padding(.vertical, 5)
                    }
                }
                if result.total > result.page_size {
                    HStack {
                        Button("Previous") { page -= 1; Task { await load() } }.disabled(page <= 1 || loading)
                        Spacer()
                        Text("Page \(result.page)").font(.caption)
                        Spacer()
                        Button("Next") { page += 1; Task { await load() } }.disabled(page * result.page_size >= result.total || loading)
                    }.buttonStyle(.borderless)
                }
            }
        }
        .navigationTitle("Library")
        .searchable(text: $search, prompt: "Title, phrase or keyword")
        .onSubmit(of: .search) { page = 1; Task { await load() } }
        .onChange(of: kind) { _, _ in page = 1; Task { await load() } }
        .refreshable { await load() }
        .task(id: refreshID) { await load() }
        .scrollContentBackground(.hidden)
        .background(Color.canvas)
    }

    @MainActor private func load() async {
        let token = UUID(); requestID = token; loading = true; error = nil
        var query = URLComponents()
        query.queryItems = [URLQueryItem(name: "q", value: search), URLQueryItem(name: "kind", value: kind), URLQueryItem(name: "page", value: String(page)), URLQueryItem(name: "page_size", value: "24")]
        do {
            let fresh: LibraryPage = try await client.get("/api/items?" + (query.percentEncodedQuery ?? "").replacingOccurrences(of: "+", with: "%2B"))
            guard requestID == token, !Task.isCancelled else { return }
            result = fresh
        } catch {
            guard requestID == token, !Task.isCancelled else { return }
            self.error = error.localizedDescription
        }
        if requestID == token { loading = false }
    }
}

struct ItemDetailView: View {
    let client: WorkspaceClient
    let id: String
    @State private var item: LibraryItem?
    @State private var error: String?
    @State private var busy = false
    @State private var editing = false
    @State private var newThreadID: String?
    @State private var file: LibraryLocalFile?

    var body: some View {
        List {
            if let error { Section { Text(error).foregroundStyle(Color.rust); Button("Retry loading") { Task { await load() } } } }
            if let item {
                Section {
                    Text(item.displayTitle).font(.title2.weight(.semibold)).foregroundStyle(Color.ink).textSelection(.enabled)
                    Text("Saved on Mac · \((item.processing_state ?? "saved").replacingOccurrences(of: "_", with: " "))").font(.caption).foregroundStyle(Color.subdued)
                    Text("Coverage: \((item.content_coverage ?? "not retrieved").replacingOccurrences(of: "_", with: " "))").font(.caption)
                    Button("Ask a question about this source") { Task { await startThread() } }.disabled(busy)
                }
                if let problem = item.retrieval_error, !problem.isEmpty {
                    Section("Processing problem") {
                        Text(problem).foregroundStyle(Color.rust).textSelection(.enabled)
                        Text("Your original is saved. A link alone is not evidence that its contents were read.").font(.caption)
                        Button("Retry processing") { Task { await retryProcessing() } }.disabled(busy)
                    }
                } else if ["failed", "retry_wait"].contains(item.processing_state ?? "") || (item.jobs ?? []).contains(where: { ["failed", "retry_wait"].contains($0.state) }) {
                    Section("Processing problem") {
                        Text("Processing did not finish. Your original remains saved.").foregroundStyle(Color.rust)
                        ForEach((item.jobs ?? []).filter { ["failed", "retry_wait"].contains($0.state) }) { job in
                            if let detail = job.error { Text(detail).font(.caption).textSelection(.enabled) }
                        }
                        Button("Retry processing") { Task { await retryProcessing() } }.disabled(busy)
                    }
                }
                Section("Original · preserved as received") {
                    if item.input_method == "dictation" { Text("System dictation transcript; not a verified verbatim recording.").font(.caption).foregroundStyle(Color.rust) }
                    if let raw = item.original_url, let url = libraryWebURL(raw) { Link(raw, destination: url).textSelection(.enabled) }
                    Text(item.original_text.flatMap { $0.isEmpty ? nil : $0 } ?? "No text was submitted. See the saved source or attachment.").textSelection(.enabled)
                    if let instruction = item.capture_instruction, !instruction.isEmpty { LabeledContent("Filing instruction") { Text(instruction).textSelection(.enabled) } }
                }
                if let correction = item.corrected_text, !correction.isEmpty { Section("Your correction · original unchanged") { Text(correction).textSelection(.enabled) } }
                Section("Your note") { Text(item.user_note.flatMap { $0.isEmpty ? nil : $0 } ?? "No additional note.").textSelection(.enabled); Button("Edit details and correction") { editing = true } }
                if let summary = item.summary, !summary.isEmpty { Section("AI summary · derived") { Text(summary).textSelection(.enabled) } }
                Section("Source versions") {
                    if (item.source_versions ?? []).isEmpty { Text("No extracted source yet.").foregroundStyle(Color.subdued) }
                    ForEach(item.source_versions ?? []) { source in
                        NavigationLink((source.coverage ?? "Saved source").replacingOccurrences(of: "_", with: " ")) { WorkspaceSourceView(client: client, id: source.id, paragraphID: nil) }
                    }
                }
                Section("Attachments") {
                    ForEach(item.attachments ?? []) { attachment in
                        Button { Task { await openAttachment(attachment) } } label: {
                            VStack(alignment: .leading) { Text(attachment.filename ?? "Saved file"); Text("Original file · saved, not parsed").font(.caption).foregroundStyle(Color.subdued) }
                        }.disabled(busy)
                    }
                    if (item.attachments ?? []).isEmpty { Text("No attachments.").foregroundStyle(Color.subdued) }
                }
                Section("Conversations") {
                    ForEach(item.threads ?? []) { thread in NavigationLink(thread.title ?? "Conversation") { ThreadView(client: client, id: thread.id) } }
                    if (item.threads ?? []).isEmpty { Text("No conversation yet.").foregroundStyle(Color.subdued) }
                }
            } else if error == nil { ProgressView("Loading saved item…") }
            if busy { ProgressView() }
        }
        .navigationTitle("Saved item")
        .scrollContentBackground(.hidden).background(Color.canvas)
        .task(id: id) { await load() }
        .refreshable { await load() }
        .navigationDestination(item: $newThreadID) { threadID in ThreadView(client: client, id: threadID) }
        .sheet(isPresented: $editing) {
            if let item { LibraryItemEditor(client: client, item: item) { Task { await load() } } }
        }
        .sheet(item: $file) { local in
            #if os(iOS)
            LibraryQuickLook(url: local.url).onDisappear { try? FileManager.default.removeItem(at: local.url.deletingLastPathComponent()) }
            #else
            VStack(spacing: 20) { Text(local.url.lastPathComponent); ShareLink("Save original file", item: local.url) }.padding()
            #endif
        }
    }

    @MainActor private func load() async {
        do { let fresh: LibraryItem = try await client.get("/api/items/" + id); if !Task.isCancelled { item = fresh; error = nil } }
        catch { if !Task.isCancelled { self.error = error.localizedDescription } }
    }
    @MainActor private func startThread() async {
        busy = true; defer { busy = false }
        do { let saved: LibrarySaved = try await client.post("/api/threads", body: ["title": String((item?.displayTitle ?? "A question").prefix(250)), "item_ids": [id]]); newThreadID = saved.id; error = nil }
        catch { self.error = error.localizedDescription }
    }
    @MainActor private func retryProcessing() async {
        busy = true; defer { busy = false }
        do { let _: LibrarySaved = try await client.post("/api/items/" + id + "/retry", body: [:]); await load() }
        catch { self.error = error.localizedDescription }
    }
    @MainActor private func openAttachment(_ attachment: LibraryAttachment) async {
        busy = true; defer { busy = false }
        do {
            let bytes = try await client.download("/api/attachments/" + attachment.id)
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let name = (attachment.filename ?? "attachment").split(separator: "/").last.map(String.init) ?? "attachment"
            let destination = folder.appendingPathComponent(name == "." || name == ".." ? "attachment" : name)
            try bytes.write(to: destination, options: .atomic)
            file = LibraryLocalFile(url: destination); error = nil
        } catch { self.error = error.localizedDescription }
    }
}

private struct LibraryItemEditor: View {
    let client: WorkspaceClient
    let item: LibraryItem
    let saved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var title: String
    @State private var note: String
    @State private var correction: String
    @State private var projects: [Project] = []
    @State private var linked: Set<String>
    @State private var saving = false
    @State private var error: String?
    init(client: WorkspaceClient, item: LibraryItem, saved: @escaping () -> Void) {
        self.client = client; self.item = item; self.saved = saved
        _linked = State(initialValue: Set(item.project_ids ?? []))
        _title = State(initialValue: item.title ?? ""); _note = State(initialValue: item.user_note ?? ""); _correction = State(initialValue: item.corrected_text ?? "")
    }
    var body: some View {
        NavigationStack {
            Form {
                TextField("Title", text: $title)
                if !projects.isEmpty {
                    Section("Projects") {
                        ForEach(projects) { p in
                            Toggle(p.title, isOn: Binding(get: { linked.contains(p.id) }, set: { checked in
                                if checked { linked.insert(p.id) } else { linked.remove(p.id) }
                            }))
                        }
                    }
                }
                Section("Additional note") { TextEditor(text: $note).frame(minHeight: 130) }
                Section("Correction · original remains unchanged") { TextEditor(text: $correction).frame(minHeight: 160) }
                if let error { Text(error).foregroundStyle(Color.rust) }
            }.disabled(saving).navigationTitle("Edit saved details")
                .task {
                    do {
                        let list: ProjectList = try await client.get("/api/projects")
                        projects = list.items
                    } catch { self.error = error.localizedDescription }
                }
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(saving) }
                    ToolbarItem(placement: .confirmationAction) { Button("Save") { Task { await save() } }.disabled(saving || title.count > 500) }
                }
                .interactiveDismissDisabled(saving)
        }
    }
    @MainActor private func save() async {
        saving = true; defer { saving = false }
        do {
            var changes: [String: Any] = [:]
            if title != (item.title ?? "") { changes["title"] = title }
            if note != (item.user_note ?? "") { changes["user_note"] = note }
            if correction != (item.corrected_text ?? "") { changes["corrected_text"] = correction }
            if linked != Set(item.project_ids ?? []) { changes["project_ids"] = linked.sorted() }
            if !changes.isEmpty {
                let _: LibrarySaved = try await client.patch("/api/items/" + item.id, body: changes)
            }
            // A later refresh failure must not present a persisted edit as a failed save.
            saved(); dismiss()
        } catch { self.error = error.localizedDescription }
    }
}

struct WorkspaceSourceView: View {
    let client: WorkspaceClient
    let id: String
    let paragraphID: String?
    @State private var source: LibrarySource?
    @State private var error: String?
    var body: some View {
        ScrollViewReader { proxy in
            List {
                if let source {
                    Section("Preserved evidence") {
                        Text((source.coverage ?? "unknown").replacingOccurrences(of: "_", with: " ")).font(.caption)
                        if let raw = source.url, let url = libraryWebURL(raw) { Link(raw, destination: url) }
                        Text("This saved version is the evidence a citation refers to. The quote must match its paragraph.").font(.caption).foregroundStyle(Color.subdued)
                    }
                    ForEach(source.paragraphs ?? []) { paragraph in
                        VStack(alignment: .leading, spacing: 8) {
                            Text(paragraph.id + (paragraph.id == paragraphID ? " · cited paragraph" : "")).font(.caption).foregroundStyle(Color.rust)
                            Text(paragraph.text).textSelection(.enabled)
                        }.id(paragraph.id).listRowBackground(paragraph.id == paragraphID ? Color.ocean.opacity(0.08) : Color.canvas)
                    }
                    if (source.paragraphs ?? []).isEmpty { Text(source.text ?? "No extracted text in this source version.").textSelection(.enabled) }
                } else if let error { Text(error).foregroundStyle(Color.rust); Button("Retry") { Task { await load() } } }
                else { ProgressView("Loading saved evidence…") }
            }
            .task(id: id) { await load(); if let paragraphID { proxy.scrollTo(paragraphID, anchor: .center) } }
            .navigationTitle("Saved source")
            .scrollContentBackground(.hidden).background(Color.canvas)
        }
    }
    @MainActor private func load() async {
        do { let fresh: LibrarySource = try await client.get("/api/sources/" + id); if !Task.isCancelled { source = fresh; error = nil } }
        catch { if !Task.isCancelled { self.error = error.localizedDescription } }
    }
}

private func libraryWebURL(_ raw: String) -> URL? {
    guard let url = URL(string: raw), ["https", "http"].contains(url.scheme?.lowercased() ?? ""), url.host != nil else { return nil }
    return url
}

#if os(iOS)
private struct LibraryQuickLook: UIViewControllerRepresentable {
    let url: URL
    func makeCoordinator() -> Coordinator { Coordinator(url: url) }
    func makeUIViewController(context: Context) -> QLPreviewController {
        let controller = QLPreviewController(); controller.dataSource = context.coordinator; return controller
    }
    func updateUIViewController(_ controller: QLPreviewController, context: Context) {}
    final class Coordinator: NSObject, QLPreviewControllerDataSource {
        let url: URL
        init(url: URL) { self.url = url }
        func numberOfPreviewItems(in controller: QLPreviewController) -> Int { 1 }
        func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem { url as NSURL }
    }
}
#endif
