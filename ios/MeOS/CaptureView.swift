import SwiftUI
import UniformTypeIdentifiers

struct CaptureView: View {
    let client: WorkspaceClient
    let onSaved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var title = ""
    @State private var url = ""
    @State private var text = ""
    @State private var note = ""
    @State private var instruction = ""
    @State private var file: Attachment?
    @State private var picking = false
    @State private var saving = false
    @State private var error: String?
    @State private var saved: String?
    @State private var key = UUID().uuidString

    private struct Attachment {
        let name: String
        let mime: String
        let data: Data
    }

    private var fields: [String: String] {
        ["title": title, "original_url": url, "original_text": text,
         "user_note": note, "capture_instruction": instruction]
    }

    var body: some View {
        Group {
            if let saved {
                ItemDetailView(client: client, id: saved)
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
                    }
            } else {
                Form {
                    Section("Original") {
                        TextField("Title (optional)", text: $title)
                        TextField("Source URL (optional)", text: $url)
                            .autocorrectionDisabled()
                            #if os(iOS)
                            .keyboardType(.URL).textInputAutocapitalization(.never)
                            #endif
                        TextField("A thought, passage or question", text: $text, axis: .vertical)
                            .lineLimit(4...15)
                        if let file {
                            Text(file.name)
                            Button("Remove attachment", role: .destructive) {
                                self.file = nil
                                key = UUID().uuidString
                            }
                        } else {
                            Button { picking = true } label: {
                                Label("Attach a file", systemImage: "paperclip")
                            }
                        }
                    }
                    Section("Optional notes") {
                        TextField("Your note", text: $note, axis: .vertical)
                        TextField("Filing instruction", text: $instruction, axis: .vertical)
                    }
                    if let error { Text(error).foregroundStyle(Color.rust) }
                }
                .scrollContentBackground(.hidden).background(Color.canvas)
                .disabled(saving)
                .navigationTitle("Capture")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Cancel") { dismiss() }.disabled(saving)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(saving ? "Saving…" : "Save") {
                            saving = true
                            Task { await save() }
                        }
                        .disabled(saving || (file == nil && url.isEmpty && text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty))
                    }
                }
                .onChange(of: fields) { key = UUID().uuidString }
                .fileImporter(isPresented: $picking, allowedContentTypes: [.data]) { result in
                    do {
                        let source = try result.get()
                        let access = source.startAccessingSecurityScopedResource()
                        defer { if access { source.stopAccessingSecurityScopedResource() } }
                        let info = try source.resourceValues(forKeys: [.fileSizeKey, .contentTypeKey])
                        guard let size = info.fileSize, size <= 25 * 1024 * 1024 else {
                            error = "Choose a file up to 25 MiB."
                            return
                        }
                        file = try Attachment(name: source.lastPathComponent,
                            mime: info.contentType?.preferredMIMEType ?? "application/octet-stream",
                            data: Data(contentsOf: source))
                        key = UUID().uuidString
                        error = nil
                    } catch { self.error = error.localizedDescription }
                }
                .interactiveDismissDisabled(saving || file != nil || fields.values.contains { !$0.isEmpty })
            }
        }
    }

    private func save() async {
        defer { saving = false }
        do {
            let item: SavedID
            if let file {
                item = try await client.upload(fields: fields, filename: file.name,
                    mimeType: file.mime, data: file.data, idempotencyKey: key)
            } else {
                item = try await client.post("/api/items", body: fields, idempotencyKey: key)
            }
            saved = item.id
            onSaved()
        } catch { self.error = error.localizedDescription }
    }
}
