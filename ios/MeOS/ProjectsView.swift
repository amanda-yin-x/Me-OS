import SwiftUI

struct ProjectList: Decodable { let items: [Project] }
struct ProjectFocus: Decodable { let focus_limit: Int }
struct NamedRecord: Decodable, Identifiable { let id: String; let title: String? }
struct ProjectAction: Decodable, Identifiable {
    let id, description, state, done_condition: String
    let minutes: Int
}
struct ProjectOutcome: Decodable, Identifiable {
    let id, body: String
    let learned, remaining_questions: String?
}
struct Project: Decodable, Identifiable {
    var id = "", title = "", question = "", why = "", success_condition = "", status = "active"
    var focus_rank = 0
    var items, threads: [NamedRecord]?
    var outcomes: [ProjectOutcome]?
    var actions: [ProjectAction]?
    var drafts: [ProjectDraft]?
}

struct ProjectsView: View {
    let client: WorkspaceClient
    var refreshID: UUID? = nil
    @State private var projects: [Project] = []
    @State private var active: [Project] = []
    @State private var error: String?
    @State private var loading = true
    @State private var adding = false

    var body: some View {
        List {
            Button { adding = true } label: { Label("New project", systemImage: "plus") }
            if let error {
                Text(error).foregroundStyle(Color.rust)
                Button("Retry") { Task { await load() } }
            } else if loading { ProgressView() }
            else if projects.isEmpty { Text("Add a question you want to work on.") }
            if !active.isEmpty { Section("In focus") { rows(active) } }
            let others = projects.filter { !Set(active.map(\.id)).contains($0.id) }
            if !others.isEmpty {
                DisclosureGroup("Other projects (\(others.count))") { rows(others) }
            }
        }
        .scrollContentBackground(.hidden).background(Color.canvas)
        .navigationTitle("Projects")
        .task(id: refreshID) { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $adding, onDismiss: { Task { await load() } }) {
            ProjectEditor(client: client, project: Project())
        }
    }

    private func rows(_ values: [Project]) -> some View {
        ForEach(values) { project in
            NavigationLink {
                ProjectView(client: client, id: project.id)
            } label: {
                VStack(alignment: .leading, spacing: 6) {
                    Text(project.title).font(.system(.title3, design: .serif))
                    if !project.question.isEmpty { Text(project.question).foregroundStyle(Color.subdued) }
                    if project.status != "active" { Text(project.status.capitalized).font(.caption) }
                }
            }
        }
    }

    private func load() async {
        defer { loading = false }
        do {
            let list: ProjectList = try await client.get("/api/projects")
            let profile: ProjectFocus = try await client.get("/api/profile")
            projects = list.items
            active = Array(projects.filter { $0.status == "active" && $0.focus_rank > 0 }
                .sorted { $0.focus_rank < $1.focus_rank }.prefix(profile.focus_limit))
            error = nil
        } catch { self.error = error.localizedDescription }
    }
}

private struct ProjectEditor: View {
    let client: WorkspaceClient
    @State var project: Project
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                TextField("Project name", text: $project.title)
                TextField("Your question", text: $project.question, axis: .vertical)
                TextField("Purpose", text: $project.why, axis: .vertical)
                TextField("What would be enough?", text: $project.success_condition, axis: .vertical)
                Picker("Status", selection: $project.status) {
                    ForEach(["active", "paused", "done"], id: \.self) { Text($0.capitalized).tag($0) }
                }
                Stepper(project.focus_rank == 0 ? "On the shelf" : "Priority \(project.focus_rank)",
                        value: $project.focus_rank, in: 0...100)
                if let error { Text(error).foregroundStyle(Color.rust) }
            }
            .navigationTitle(project.id.isEmpty ? "New project" : "Edit project")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") { busy = true; Task { await save() } }
                        .disabled(project.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .disabled(busy).interactiveDismissDisabled(busy)
        }
    }

    private func save() async {
        defer { busy = false }
        let fields: [String: Any] = ["title": project.title, "question": project.question, "why": project.why,
            "success_condition": project.success_condition, "status": project.status, "focus_rank": project.focus_rank]
        do {
            if project.id.isEmpty {
                let _: SavedID = try await client.post("/api/projects", body: fields)
            } else {
                let _: SavedID = try await client.patch("/api/projects/"+project.id, body: fields)
            }
            dismiss()
        } catch { self.error = error.localizedDescription }
    }
}

struct ProjectView: View {
    let client: WorkspaceClient
    let id: String
    @State private var project: Project?
    @State private var error: String?
    @State private var editing = false
    @State private var result = ""
    @State private var newAction = ""
    @State private var condition = ""
    @State private var minutes = 20
    @State private var busy = false
    @State private var outcomeAction: String?
    @State private var thread: String?

    var body: some View {
        List {
            if let error {
                Text(error).foregroundStyle(Color.rust)
                Button("Retry") { Task { await load() } }
            }
            if let p = project {
                Section {
                    Text(p.question.isEmpty ? p.title : p.question).font(.system(.title2, design: .serif))
                    if !p.success_condition.isEmpty { Text(p.success_condition).foregroundStyle(Color.subdued) }
                    if !p.why.isEmpty { DisclosureGroup("Purpose") { Text(p.why) } }
                    Button("Edit project") { editing = true }
                }
                actions(p)
                DisclosureGroup("Sources (\(p.items?.count ?? 0))") {
                    ForEach(p.items ?? []) { item in
                        NavigationLink(item.title ?? "Source") { ItemDetailView(client: client, id: item.id) }
                    }
                }
                DisclosureGroup("Conversations") {
                    ForEach(p.threads ?? []) { item in
                        NavigationLink(item.title ?? "Conversation") { ThreadView(client: client, id: item.id) }
                    }
                    Button("Start a conversation") {
                        perform {
                            let saved: SavedID = try await client.post("/api/threads", body: ["project_id": id, "title": p.title])
                            thread = saved.id
                        }
                    }
                }
                outcomes(p)
                DisclosureGroup("Drafts") {
                    NavigationLink("Create a draft") { DraftView(client: client, projectID: id) }
                    ForEach(p.drafts ?? []) { draft in
                        NavigationLink {
                            DraftView(client: client, projectID: id, existing: draft)
                        } label: {
                            VStack(alignment: .leading) {
                                Text(draft.format.capitalized + " · " + draft.state)
                                Text(draft.body).lineLimit(2).foregroundStyle(Color.subdued)
                            }
                        }
                    }
                }
            } else if error == nil { ProgressView() }
        }
        .disabled(busy).scrollContentBackground(.hidden).background(Color.canvas)
        .navigationTitle(project?.title ?? "Project")
        .task { await load() }
        .refreshable { await load() }
        .navigationDestination(item: $thread) { ThreadView(client: client, id: $0) }
        .sheet(isPresented: $editing, onDismiss: { Task { await load() } }) {
            if let project { ProjectEditor(client: client, project: project) }
        }
    }

    @ViewBuilder private func actions(_ p: Project) -> some View {
        Section("Actions") {
            ForEach((p.actions ?? []).filter { !["done", "dropped"].contains($0.state) }) { action in
                VStack(alignment: .leading, spacing: 8) {
                    Text(action.description).font(.headline)
                    Text(action.done_condition)
                    Text("\(action.state.capitalized) · \(action.minutes) min").foregroundStyle(Color.subdued)
                    HStack {
                        if action.state == "accepted" {
                            Button("Mark done") { change(action, to: "done") }
                            Button("Pause") { change(action, to: "paused") }
                        } else {
                            Button("Accept") { change(action, to: "accepted") }
                        }
                    }.buttonStyle(.borderless)
                }
            }
            DisclosureGroup("Propose an action") {
                TextField("What will you do?", text: $newAction, axis: .vertical)
                TextField("Done when…", text: $condition, axis: .vertical)
                Stepper("\(minutes) minutes", value: $minutes, in: 1...480)
                Button("Save proposal") {
                    perform {
                        let _: SavedID = try await client.post("/api/actions", body: ["project_id": id,
                            "description": newAction, "done_condition": condition, "minutes": minutes, "state": "proposed"])
                        newAction = ""; condition = ""
                    }
                }.disabled(newAction.isEmpty || condition.isEmpty)
            }
        }
    }

    private func outcomes(_ p: Project) -> some View {
        DisclosureGroup("Outcomes") {
            Picker("Action", selection: $outcomeAction) {
                Text("No action").tag(nil as String?)
                ForEach(p.actions ?? []) { Text($0.description).tag(Optional($0.id)) }
            }
            TextField("What did you observe?", text: $result, axis: .vertical)
            Button("Save outcome") {
                perform {
                    var fields: [String: Any] = ["project_id": id, "body": result]
                    if let outcomeAction { fields["action_id"] = outcomeAction }
                    let _: SavedID = try await client.post("/api/outcomes", body: fields)
                    result = ""; outcomeAction = nil
                }
            }.disabled(result.isEmpty)
            ForEach(p.outcomes ?? []) { outcome in
                VStack(alignment: .leading) {
                    Text(outcome.body)
                    if let learned = outcome.learned, !learned.isEmpty { Text(learned) }
                    if let question = outcome.remaining_questions, !question.isEmpty { Text(question) }
                    NavigationLink("Draft from this outcome") {
                        DraftView(client: client, projectID: id, selected: [outcome.id])
                    }
                }
            }
        }
    }

    private func change(_ action: ProjectAction, to state: String) {
        perform {
            let _: SavedID = try await client.patch("/api/actions/"+action.id, body: ["state": state])
        }
    }

    private func perform(_ action: @escaping () async throws -> Void) {
        busy = true
        Task {
            defer { busy = false }
            do { try await action(); await load() }
            catch { self.error = error.localizedDescription }
        }
    }

    private func load() async {
        do {
            project = try await client.get("/api/projects/"+id)
            error = nil
        } catch { self.error = error.localizedDescription }
    }
}
