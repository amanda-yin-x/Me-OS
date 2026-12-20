import Foundation

/// Runs on macOS with an isolated loopback test server. Never reads the Keychain.
@main
struct ClientCheck {
    static func main() async throws {
        let env = ProcessInfo.processInfo.environment
        let origin = CommandLine.arguments[1]
        precondition(origin.hasPrefix("http://127.0.0.1:"))
        let password = env["APP_PASSWORD"]!
        let client = try WorkspaceClient(server: origin, username: "test-user", password: password)
        for bad in ["http://example.org", "https://user:pw@example.org", "https://example.org/path", "https://example.org/?token=bad"] {
            precondition((try? WorkspaceClient(server: bad, username: "test-user", password: password)) == nil)
        }
        do {
            let wrong = try WorkspaceClient(server: origin, username: "test-user", password: "incorrect")
            let _: WorkspaceStatus = try await wrong.get("/api/status")
            fatalError("Wrong password was accepted")
        } catch WorkspaceClientError.unauthorized {}
        let status: WorkspaceStatus = try await client.get("/api/status")
        precondition(status.llm_mode == "disabled" && !status.inbox_configured && !status.karakeep_configured)
        let old: Profile = try await client.get("/api/profile")
        let profile: Profile = try await client.patch("/api/profile", body: ["revision": old.revision, "goals": "SYNTHETIC"])
        precondition(profile.goals == "SYNTHETIC")
        let project: Project = try await client.post("/api/projects", body: ["title": "SYNTHETIC question", "focus_rank": 1])
        let key = UUID().uuidString
        let note = "SYNTHETIC · 先别申请。\nCheck 20% of the cases e\u{301}."
        let fields = ["original_text": note, "title": "SYNTHETIC evidence"]
        let bytes = Data("SYNTHETIC file 中文".utf8)
        func upload() async throws -> SavedID {
            try await client.upload(fields: fields, filename: "example.txt", mimeType: "text/plain",
                                    data: bytes, idempotencyKey: key)
        }
        let saved = try await upload()
        let repeated = try await upload()
        precondition(saved.id == repeated.id)
        let search: LibraryPage = try await client.get("/api/items?q=SYNTHETIC&kind=note")
        precondition(search.total == 1)
        let _: SavedID = try await client.patch("/api/items/"+saved.id, body: ["project_ids": [project.id]])
        let item: LibraryItem = try await client.get("/api/items/"+saved.id)
        precondition(item.original_text?.utf8.elementsEqual(note.utf8) == true && item.attachments?.count == 1)
        let attachment = try await client.download("/api/attachments/"+item.attachments!.first!.id)
        precondition(attachment == bytes)
        let source: LibrarySource = try await client.get("/api/sources/"+item.source_versions!.first!.id)
        precondition(source.text == note)
        let thread: SavedID = try await client.post("/api/threads", body: [
            "title": "SYNTHETIC discussion", "item_ids": [saved.id], "project_id": project.id])
        let _: SavedID = try await client.post("/api/threads/"+thread.id+"/messages", body: ["body": "SYNTHETIC question"])
        let messages: ThreadRecord = try await client.get("/api/threads/"+thread.id)
        precondition(messages.messages?.first?.body == "SYNTHETIC question")
        let action: TodayAction = try await client.post("/api/actions", body: [
            "description": "SYNTHETIC check one quote", "done_condition": "Compared", "minutes": 10, "project_id": project.id])
        let proposed: TodaySnapshot = try await client.get("/api/today")
        precondition(proposed.nextAction == nil && proposed.continueThread?.id == thread.id)
        let _: SavedID = try await client.patch("/api/actions/"+action.id, body: ["state": "accepted"])
        let accepted: TodaySnapshot = try await client.get("/api/today")
        precondition(accepted.nextAction?.id == action.id)
        let outcome: SavedID = try await client.post("/api/outcomes", body: [
            "project_id": project.id, "action_id": action.id, "body": "SYNTHETIC checked"])
        let choices: DraftOptions = try await client.get("/api/records?project_id="+project.id)
        precondition(choices.items.contains { $0.id == outcome.id })
        let draft: ProjectDraft = try await client.post("/api/drafts", body: [
            "project_id": project.id, "selected_record_ids": [outcome.id], "body": "SYNTHETIC selected result"])
        let exported = try await client.download("/api/drafts/"+draft.id+"/export")
        let markdown = String(decoding: exported, as: UTF8.self)
        precondition(markdown.contains(outcome.id) && !markdown.contains(saved.id) && !markdown.contains(note))
        let detail: Project = try await client.get("/api/projects/"+project.id)
        precondition(detail.items?.first?.id == saved.id && detail.drafts?.first?.id == draft.id)
        print("Passed the Swift client contract with disposable credentials and data.")
    }
}
