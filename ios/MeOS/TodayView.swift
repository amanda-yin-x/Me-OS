import SwiftUI

/// A small, source-backed entry point into the workspace. The Mac remains the
/// system of record; selecting a session duration never changes an action.
@MainActor
struct TodayView: View {
    let client: WorkspaceClient
    var refreshID: UUID? = nil

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @AppStorage("meos.today.sessionMinutes") private var sessionMinutes = 20
    @ScaledMetric(relativeTo: .largeTitle) private var focusTitleSize: CGFloat = 36

    @State private var snapshot: TodaySnapshot?
    @State private var isLoading = false
    @State private var isMutating = false
    @State private var requestVersion = 0
    @State private var errorMessage: String?
    @State private var errorTitle = "Couldn’t open Today"
    @State private var errorIsRefresh = true
    @State private var confirmation: String?
    @State private var moreExpanded = false
    @State private var reviewExpanded = false
    @State private var reviewResults = ""
    @State private var reviewPause = ""
    @State private var reviewNext = ""
    @State private var reviewDirty = false
    @State private var isSavingReview = false
    @State private var reviewError: String?
    @State private var reviewNotice: String?
    @State private var resizingAction: TodayAction?
    @State private var outcomeAction: TodayAction?
    @State private var pendingDrop: TodayAction?
    @State private var showDropConfirmation = false
    @State private var newThread: TodayThreadRoute?

    var body: some View {
        GeometryReader { geometry in
            ScrollView {
                VStack(alignment: .leading, spacing: 28) {
                    dateAndDuration
                    if let errorMessage {
                        recoveryMessage(errorMessage)
                    }
                    if let snapshot {
                        focus(snapshot, wide: geometry.size.width > 700 && !dynamicTypeSize.isAccessibilitySize)
                        if let confirmation {
                            Text(confirmation)
                                .font(.subheadline)
                                .foregroundStyle(Color.subdued)
                                .accessibilityLabel(confirmation)
                        }
                        reading(snapshot)
                        weeklyReview(snapshot)
                    } else if isLoading {
                        ProgressView("Opening your workspace…")
                            .frame(maxWidth: .infinity, minHeight: 160)
                            .tint(Color.ocean)
                    }
                }
                .frame(maxWidth: 1080, alignment: .leading)
                .padding(.horizontal, geometry.size.width < 400 ? 20 : 28)
                .padding(.top, 20)
                .padding(.bottom, 36)
                .frame(maxWidth: .infinity, alignment: .center)
            }
            .background(Color.canvas)
            .refreshable { await load() }
        }
        .background(Color.canvas)
        .foregroundStyle(Color.ink)
        .navigationTitle("Today")
        .todayInlineNavigationTitle()
        .task(id: refreshID) { await load() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                Task { await load() }
            }
        }
        .navigationDestination(item: $newThread) { route in
            ThreadView(client: client, id: route.id)
        }
        .sheet(item: $resizingAction) { action in
            TodayResizeSheet(client: client, action: action, availableMinutes: validSessionMinutes) { saved in
                if snapshot?.nextAction?.id == saved.id {
                    snapshot?.nextAction = saved
                }
                confirmation = "Action updated."
                Task { await load(force: true) }
            }
        }
        .sheet(item: $outcomeAction) { action in
            TodayOutcomeSheet(client: client, action: action) {
                confirmation = "Outcome saved. No next step required."
                Task { await load(force: true) }
            }
        }
        .confirmationDialog("Drop this action?", isPresented: $showDropConfirmation, titleVisibility: .visible) {
            Button("Drop action", role: .destructive) {
                guard let action = pendingDrop else { return }
                Task { await changeAction(action, state: "dropped") }
            }
            Button("Keep action", role: .cancel) {
                pendingDrop = nil
            }
        } message: {
            Text("It will leave Today. The saved action and its history are kept.")
        }
    }

    private var validSessionMinutes: Int {
        [0, 5, 20, 30, 60].contains(sessionMinutes) ? sessionMinutes : 20
    }

    private var dateAndDuration: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 16) {
                dateLabel
                Spacer(minLength: 12)
                durationPicker
            }
            VStack(alignment: .leading, spacing: 8) {
                dateLabel
                durationPicker
            }
        }
    }

    private var dateLabel: some View {
        Text(Date.now.formatted(Date.FormatStyle().weekday(.wide).month(.wide).day().locale(Locale(identifier: "en_US"))))
            .font(.system(.title3, design: .serif).italic())
            .foregroundStyle(Color.rust)
            .fixedSize(horizontal: false, vertical: true)
    }

    private var durationPicker: some View {
        Picker("Time available", selection: $sessionMinutes) {
            Text("5 min").tag(5)
            Text("20 min").tag(20)
            Text("30 min").tag(30)
            Text("60 min").tag(60)
            Text("Open ended").tag(0)
        }
        .pickerStyle(.menu)
        .tint(Color.ink)
        .frame(minHeight: 44)
        .accessibilityLabel("Time available")
        .accessibilityHint("Changes the session prompt. Your accepted action stays unchanged.")
    }

    @ViewBuilder
    private func focus(_ data: TodaySnapshot, wide: Bool) -> some View {
        if wide {
            HStack(alignment: .center, spacing: 32) {
                focusCopy(data)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .layoutPriority(1)
                shore
                    .frame(maxWidth: 380)
            }
        } else {
            VStack(alignment: .leading, spacing: 24) {
                focusCopy(data)
                shore
                    .frame(maxWidth: 230)
                    .frame(maxWidth: .infinity)
            }
        }
    }

    private var shore: some View {
        Image("Shore")
            .resizable()
            .scaledToFit()
            .accessibilityHidden(true)
            .allowsHitTesting(false)
    }

    private func focusCopy(_ data: TodaySnapshot) -> some View {
        VStack(alignment: .leading, spacing: 18) {
            Text(focusTitle(data))
                .font(.system(size: focusTitleSize, weight: .regular, design: .serif))
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .accessibilityAddTraits(.isHeader)
            Text(focusPrompt(data))
                .font(.body)
                .foregroundStyle(Color.subdued)
                .fixedSize(horizontal: false, vertical: true)
            primaryAction(data)
                .buttonStyle(.borderedProminent)
                .foregroundStyle(.white)
                .tint(Color.ocean)
                .controlSize(.large)
                .disabled(isMutating)
                .padding(.top, 4)
            if data.nextAction != nil || data.continueThread != nil || !data.candidates.isEmpty {
                DisclosureGroup(isExpanded: $moreExpanded) {
                    moreOptions(data)
                        .padding(.top, 10)
                } label: {
                    Text("More options").frame(minHeight: 44, alignment: .leading)
                }
                .tint(Color.subdued)
                .font(.body)
            }
        }
    }

    private func focusTitle(_ data: TodaySnapshot) -> String {
        if let action = data.nextAction { return action.description }
        if let thread = data.continueThread { return thread.displayTitle }
        if let source = data.candidates.first { return source.displayTitle }
        return "What do you want to find out?"
    }

    private func isOversized(_ action: TodayAction) -> Bool {
        validSessionMinutes != 0 && action.minutes > validSessionMinutes
    }

    private func focusPrompt(_ data: TodaySnapshot) -> String {
        if let action = data.nextAction {
            if isOversized(action) {
                return "This step takes \(action.minutes) min. Trim it to fit or keep the full step."
            }
            return action.doneCondition
        }
        guard data.continueThread != nil || !data.candidates.isEmpty else {
            return "Start a question, or capture something to return to later."
        }
        switch validSessionMinutes {
        case 5: return "Write down one thing you still need to check."
        case 20: return "Read one passage, then write the claim in your own words."
        case 30: return "Check one claim against the source and record what changed."
        case 60: return "Predict for 5 minutes, read for 25, test for 20 and recall for 10."
        default: return "Pick up the last open question."
        }
    }

    @ViewBuilder
    private func primaryAction(_ data: TodaySnapshot) -> some View {
        if let action = data.nextAction {
            if isOversized(action) {
                Button("Make smaller") { resizingAction = action }
            } else {
                Button(isMutating ? "Saving…" : "Mark done") {
                    Task { await changeAction(action, state: "done") }
                }
            }
        } else if let thread = data.continueThread {
            NavigationLink {
                ThreadView(client: client, id: thread.id)
            } label: {
                Text("Continue")
            }
        } else if let source = data.candidates.first {
            NavigationLink {
                ItemDetailView(client: client, id: source.id)
            } label: {
                Text("Read source")
            }
        } else {
            Button(isMutating ? "Opening…" : "Start a question") {
                Task { await createConversation() }
            }
        }
    }

    private func moreOptions(_ data: TodaySnapshot) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if let action = data.nextAction {
                if isOversized(action) {
                    Text("Done when: \(action.doneCondition)")
                        .foregroundStyle(Color.subdued)
                    Button("Mark done") {
                        Task { await changeAction(action, state: "done") }
                    }
                } else {
                    Button("Make smaller") { resizingAction = action }
                }
                if let why = action.why, !why.isEmpty {
                    Text(why).foregroundStyle(Color.subdued)
                }
                Button("Pause") {
                    Task { await changeAction(action, state: "paused") }
                }
                Button("Record outcome") { outcomeAction = action }
                Button("Drop action", role: .destructive) {
                    pendingDrop = action
                    showDropConfirmation = true
                }
                if let threadID = action.threadID {
                    NavigationLink("Open question") { ThreadView(client: client, id: threadID) }
                }
                if let itemID = action.itemID {
                    NavigationLink("Open source") { ItemDetailView(client: client, id: itemID) }
                }
                if let projectID = action.projectID {
                    NavigationLink("Open project") { ProjectView(client: client, id: projectID) }
                }
            }
            if let thread = data.continueThread {
                if data.nextAction != nil && data.nextAction?.threadID != thread.id {
                    NavigationLink("Resume \(thread.displayTitle)") {
                        ThreadView(client: client, id: thread.id)
                    }
                }
                if let question = thread.lastQuestion, !question.isEmpty {
                    Text(question)
                        .foregroundStyle(Color.subdued)
                        .textSelection(.enabled)
                }
                ForEach(thread.openQuestions ?? []) { question in
                    Text(question.body)
                        .foregroundStyle(Color.subdued)
                        .textSelection(.enabled)
                }
            }
            if data.nextAction == nil, data.continueThread == nil, let source = data.candidates.first {
                Button("Not now") { Task { await snooze(source) } }
            }
            if data.nextAction != nil || data.continueThread != nil || !data.candidates.isEmpty {
                Button("New question") { Task { await createConversation() } }
            }
        }
        .buttonStyle(TodayQuietButtonStyle())
        .tint(Color.ocean)
        .disabled(isMutating)
    }

    private func optionalReading(_ data: TodaySnapshot) -> [TodayItem] {
        let focusedSourceID = data.nextAction == nil && data.continueThread == nil ? data.candidates.first?.id : nil
        return Array(data.candidates.filter {
            $0.id != focusedSourceID && $0.id != data.nextAction?.itemID && $0.savedOnly != true
        }.prefix(2))
    }

    @ViewBuilder
    private func reading(_ data: TodaySnapshot) -> some View {
        let sources = optionalReading(data)
        if !sources.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Divider()
                Text("From the library")
                    .font(.system(.title2, design: .serif))
                    .accessibilityAddTraits(.isHeader)
                ForEach(sources) { source in
                    HStack(alignment: .center, spacing: 16) {
                        NavigationLink {
                            ItemDetailView(client: client, id: source.id)
                        } label: {
                            Text(source.displayTitle)
                                .lineLimit(2)
                                .font(.body.weight(.medium))
                                .foregroundStyle(Color.ink)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .multilineTextAlignment(.leading)
                        }
                        .buttonStyle(.plain)
                        Button("Not now") { Task { await snooze(source) } }
                            .font(.subheadline)
                            .buttonStyle(.borderless)
                            .foregroundStyle(Color.subdued)
                            .frame(minWidth: 64, minHeight: 44)
                            .accessibilityLabel("Not now: \(source.displayTitle)")
                            .accessibilityHint("Hide this source from Today for one week.")
                            .disabled(isMutating)
                    }
                    Divider()
                }
            }
        }
    }

    private func weeklyReview(_ data: TodaySnapshot) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Divider()
            DisclosureGroup(isExpanded: $reviewExpanded) {
                VStack(alignment: .leading, spacing: 18) {
                    ForEach(data.projects) { project in
                        NavigationLink(project.title) {
                            ProjectView(client: client, id: project.id)
                        }
                        .frame(minHeight: 44, alignment: .leading)
                    }
                    reviewField("What did you finish?", text: Binding(
                        get: { reviewResults },
                        set: { reviewResults = $0; reviewDirty = true }
                    ))
                    reviewField("What can wait?", text: Binding(
                        get: { reviewPause },
                        set: { reviewPause = $0; reviewDirty = true }
                    ))
                    reviewField("What comes next?", text: Binding(
                        get: { reviewNext },
                        set: { reviewNext = $0; reviewDirty = true }
                    ))
                    if let reviewError {
                        Text(reviewError)
                            .font(.subheadline)
                            .foregroundStyle(Color.rust)
                            .textSelection(.enabled)
                    }
                    Button(isSavingReview ? "Saving…" : "Save reflection") {
                        Task { await saveReview() }
                    }
                    .buttonStyle(.bordered)
                    .tint(Color.ocean)
                    .controlSize(.large)
                    .disabled(isSavingReview)
                    if let reviewNotice {
                        Text(reviewNotice).font(.subheadline).foregroundStyle(Color.subdued)
                    }
                    Text("No next step is required.")
                        .font(.subheadline)
                        .foregroundStyle(Color.subdued)
                }
                .padding(.top, 16)
            } label: {
                Text("Weekly review").frame(minHeight: 44, alignment: .leading)
            }
            .font(.body)
            .tint(Color.subdued)
        }
    }

    private func reviewField(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.body)
            TextField(title, text: text, axis: .vertical)
                .lineLimit(2...8)
                .textFieldStyle(.roundedBorder)
                .todaySentenceInput()
                .accessibilityLabel(title)
        }
    }

    private func recoveryMessage(_ message: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Label(errorTitle, systemImage: "exclamationmark.triangle")
                .font(.headline)
            Text(message)
                .font(.body)
                .foregroundStyle(Color.subdued)
                .textSelection(.enabled)
            Button(isLoading ? "Refreshing…" : errorIsRefresh ? "Try again" : "Refresh status") {
                Task { await load() }
            }
            .buttonStyle(.bordered)
            .frame(minHeight: 44)
            .disabled(isLoading)
        }
        .padding(.vertical, 10)
    }

    private func load(force: Bool = false) async {
        if !force && (isLoading || isMutating) { return }
        requestVersion += 1
        let version = requestVersion
        isLoading = true
        defer {
            if version == requestVersion { isLoading = false }
        }
        do {
            let response: TodaySnapshot = try await client.get("/api/today")
            guard !Task.isCancelled, version == requestVersion else { return }
            snapshot = response
            errorMessage = nil
            if !reviewDirty {
                reviewResults = response.review?["results"]?.stringValue ?? ""
                reviewPause = response.review?["pause"]?.stringValue ?? ""
                reviewNext = response.review?["next"]?.stringValue ?? ""
            }
        } catch is CancellationError {
            // Navigating away is not a connection failure.
        } catch {
            guard version == requestVersion else { return }
            errorTitle = snapshot == nil ? "Couldn’t open Today" : "Couldn’t refresh Today"
            errorIsRefresh = true
            errorMessage = error.localizedDescription
        }
    }

    private func changeAction(_ action: TodayAction, state: String) async {
        guard !isMutating else { return }
        isMutating = true
        defer { isMutating = false }
        do {
            let _: TodayAction = try await client.patch("/api/actions/\(action.id)", body: ["state": state])
            if snapshot?.nextAction?.id == action.id { snapshot?.nextAction = nil }
            moreExpanded = false
            pendingDrop = nil
            confirmation = state == "done" ? "Action marked done." : state == "paused" ? "Action paused." : "Action dropped; its history is preserved."
            await load(force: true)
        } catch {
            errorTitle = "Action not confirmed"
            errorIsRefresh = false
            errorMessage = "The action was not confirmed saved. \(error.localizedDescription)"
        }
    }

    private func snooze(_ source: TodayItem) async {
        guard !isMutating else { return }
        isMutating = true
        defer { isMutating = false }
        do {
            let _: TodayRecordID = try await client.post("/api/feedback", body: [
                "target_id": source.id, "value": "not_now", "reason": ""
            ])
            snapshot?.candidates.removeAll { $0.id == source.id }
            confirmation = "Hidden from Today for one week. Your interests are unchanged."
            await load(force: true)
        } catch {
            errorTitle = "Feedback not confirmed"
            errorIsRefresh = false
            errorMessage = "The feedback was not confirmed saved. \(error.localizedDescription)"
        }
    }

    private func createConversation() async {
        guard !isMutating else { return }
        isMutating = true
        defer { isMutating = false }
        do {
            let created: TodayRecordID = try await client.post("/api/threads", body: [
                "title": "A question to explore", "item_ids": [String]()
            ])
            errorMessage = nil
            newThread = TodayThreadRoute(id: created.id)
        } catch {
            errorTitle = "Conversation not confirmed"
            errorIsRefresh = false
            errorMessage = "The conversation was not confirmed created. \(error.localizedDescription)"
        }
    }

    private func saveReview() async {
        guard !isSavingReview else { return }
        isSavingReview = true
        reviewError = nil
        reviewNotice = nil
        let submittedResults = reviewResults
        let submittedPause = reviewPause
        let submittedNext = reviewNext
        defer { isSavingReview = false }
        do {
            let profile: TodayProfile = try await client.get("/api/profile")
            var review = profile.review?.mapValues { $0.foundationValue } ?? [:]
            review["results"] = submittedResults
            review["pause"] = submittedPause
            review["next"] = submittedNext
            let _: TodayProfile = try await client.patch("/api/profile", body: [
                "revision": profile.revision, "review": review
            ])
            if reviewResults == submittedResults && reviewPause == submittedPause && reviewNext == submittedNext {
                reviewDirty = false
            }
            reviewNotice = "Reflection saved."
            await load(force: true)
        } catch {
            reviewError = "Your reflection is still here. It was not confirmed saved: \(error.localizedDescription)"
        }
    }
}

@MainActor
private struct TodayResizeSheet: View {
    let client: WorkspaceClient
    let action: TodayAction
    let availableMinutes: Int
    let onSaved: (TodayAction) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var description: String
    @State private var minutes: String
    @State private var doneCondition: String
    @State private var isSaving = false
    @State private var errorMessage: String?

    init(client: WorkspaceClient, action: TodayAction, availableMinutes: Int, onSaved: @escaping (TodayAction) -> Void) {
        self.client = client
        self.action = action
        self.availableMinutes = availableMinutes
        self.onSaved = onSaved
        _description = State(initialValue: action.description)
        _minutes = State(initialValue: String(action.minutes))
        _doneCondition = State(initialValue: action.doneCondition)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("What will you do?", text: $description, axis: .vertical)
                        .lineLimit(2...6)
                        .todaySentenceInput()
                    TextField("Estimated minutes", text: $minutes)
                        .todayNumberKeyboard()
                    TextField("Done when…", text: $doneCondition, axis: .vertical)
                        .lineLimit(2...6)
                        .todaySentenceInput()
                } header: {
                    Text("A small, observable step")
                } footer: {
                    Text(availableMinutes > 0 ? "You chose \(availableMinutes) minutes. The existing estimate stays unchanged until you save." : "Review the action and save only the change you want.")
                }
                if let errorMessage {
                    Section { Text(errorMessage).foregroundStyle(Color.rust) }
                }
            }
            .scrollContentBackground(.hidden)
            .background(Color.canvas)
            .navigationTitle("Make it smaller")
            .todayInlineNavigationTitle()
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }.disabled(isSaving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(isSaving ? "Saving…" : "Save") { Task { await save() } }
                        .disabled(isSaving || !isValid)
                }
            }
            .tint(Color.ocean)
            .interactiveDismissDisabled(isSaving)
        }
    }

    private var isValid: Bool {
        guard let value = Int(minutes), (1...480).contains(value) else { return false }
        return !description.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !doneCondition.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func save() async {
        guard isValid, !isSaving, let value = Int(minutes) else { return }
        isSaving = true
        errorMessage = nil
        defer { isSaving = false }
        do {
            let changed: TodayAction = try await client.patch("/api/actions/\(action.id)", body: [
                "description": description, "minutes": value, "done_condition": doneCondition
            ])
            onSaved(changed)
            dismiss()
        } catch {
            errorMessage = "Your edits are still here. Save was not confirmed: \(error.localizedDescription)"
        }
    }
}

@MainActor
private struct TodayOutcomeSheet: View {
    let client: WorkspaceClient
    let action: TodayAction
    let onSaved: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var bodyText = ""
    @State private var remainingQuestions = ""
    @State private var artifactURL = ""
    @State private var isSaving = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("What happened?") {
                    TextField("What did you try or notice?", text: $bodyText, axis: .vertical)
                        .lineLimit(4...12)
                        .todaySentenceInput()
                }
                Section("Optional") {
                    TextField("What is still unresolved?", text: $remainingQuestions, axis: .vertical)
                        .lineLimit(2...6)
                        .todaySentenceInput()
                    TextField("Artifact URL", text: $artifactURL)
                        .todayURLKeyboard()
                }
                Section {
                    Text("This records an outcome without creating a new action or changing the current action’s status.")
                        .foregroundStyle(Color.subdued)
                }
                if let errorMessage {
                    Section { Text(errorMessage).foregroundStyle(Color.rust) }
                }
            }
            .scrollContentBackground(.hidden)
            .background(Color.canvas)
            .navigationTitle("Record outcome")
            .todayInlineNavigationTitle()
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }.disabled(isSaving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(isSaving ? "Saving…" : "Save") { Task { await save() } }
                        .disabled(isSaving || bodyText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
            .tint(Color.ocean)
            .interactiveDismissDisabled(isSaving)
        }
    }

    private func save() async {
        guard !isSaving, !bodyText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        if !artifactURL.isEmpty {
            guard let url = URL(string: artifactURL), let scheme = url.scheme?.lowercased(), ["http", "https"].contains(scheme), url.host != nil else {
                errorMessage = "Use a complete http or https URL, or leave the artifact field empty."
                return
            }
        }
        isSaving = true
        errorMessage = nil
        defer { isSaving = false }
        var payload: [String: Any] = [
            "action_id": action.id, "body": bodyText,
            "remaining_questions": remainingQuestions, "artifact_url": artifactURL
        ]
        if let projectID = action.projectID { payload["project_id"] = projectID }
        if let itemID = action.itemID { payload["item_id"] = itemID }
        do {
            let _: TodayRecordID = try await client.post("/api/outcomes", body: payload)
            onSaved()
            dismiss()
        } catch {
            errorMessage = "Your observation is still here. Save was not confirmed: \(error.localizedDescription)"
        }
    }
}

struct TodaySnapshot: Decodable {
    var nextAction: TodayAction?
    let continueThread: TodayThread?
    var candidates: [TodayItem]
    let projects: [TodayProject]
    let review: [String: TodayJSONValue]?

    enum CodingKeys: String, CodingKey {
        case nextAction = "next_action"
        case continueThread = "continue_thread"
        case candidates, projects, review
    }
}

struct TodayAction: Decodable, Identifiable {
    let id: String
    let description: String
    let minutes: Int
    let doneCondition: String
    let why: String?
    let projectID: String?
    let itemID: String?
    let threadID: String?

    enum CodingKeys: String, CodingKey {
        case id, description, minutes, why
        case doneCondition = "done_condition"
        case projectID = "project_id"
        case itemID = "item_id"
        case threadID = "thread_id"
    }
}

struct TodayThread: Decodable, Identifiable {
    let id: String
    let title: String?
    let lastQuestion: String?
    let openQuestions: [TodayQuestion]?

    var displayTitle: String {
        if let title, !title.isEmpty { return title }
        return lastQuestion ?? "A question to explore"
    }

    enum CodingKeys: String, CodingKey {
        case id, title
        case lastQuestion = "last_question"
        case openQuestions = "open_questions"
    }
}

struct TodayQuestion: Decodable, Identifiable {
    let id: String
    let body: String
}

struct TodayItem: Decodable, Identifiable {
    let id: String
    let title: String?
    let originalText: String?
    let originalURL: String?
    let savedOnly: Bool?

    var displayTitle: String {
        if let title, !title.isEmpty { return title }
        if let originalText, !originalText.isEmpty { return String(originalText.prefix(100)) }
        if let originalURL, !originalURL.isEmpty { return originalURL }
        return "Saved source"
    }

    enum CodingKeys: String, CodingKey {
        case id, title
        case originalText = "original_text"
        case originalURL = "original_url"
        case savedOnly = "saved_only"
    }
}

struct TodayProject: Decodable, Identifiable {
    let id: String
    let title: String
}

struct TodayProfile: Decodable {
    let revision: Int
    let review: [String: TodayJSONValue]?
}

struct TodayRecordID: Decodable {
    let id: String
}

private struct TodayThreadRoute: Hashable {
    let id: String
}

/// Preserve fields that another workspace surface may add to the review object.
/// Saving the three visible fields must not erase its dismiss/share preference.
enum TodayJSONValue: Codable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case array([TodayJSONValue])
    case object([String: TodayJSONValue])
    case null

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() { self = .null }
        else if let value = try? container.decode(Bool.self) { self = .bool(value) }
        else if let value = try? container.decode(String.self) { self = .string(value) }
        else if let value = try? container.decode(Double.self) { self = .number(value) }
        else if let value = try? container.decode([TodayJSONValue].self) { self = .array(value) }
        else { self = .object(try container.decode([String: TodayJSONValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .number(let value): try container.encode(value)
        case .bool(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        case .null: try container.encodeNil()
        }
    }

    var stringValue: String? {
        if case .string(let value) = self { return value }
        return nil
    }

    var foundationValue: Any {
        switch self {
        case .string(let value): return value
        case .number(let value): return value
        case .bool(let value): return value
        case .array(let value): return value.map { $0.foundationValue }
        case .object(let value): return value.mapValues { $0.foundationValue }
        case .null: return NSNull()
        }
    }
}

private struct TodayQuietButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(configuration.role == .destructive ? Color.rust : Color.ocean)
            .frame(minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
            .opacity(!isEnabled ? 0.5 : configuration.isPressed ? 0.7 : 1)
    }
}

private extension View {
    @ViewBuilder
    func todayInlineNavigationTitle() -> some View {
        #if os(iOS)
        navigationBarTitleDisplayMode(.inline)
        #else
        self
        #endif
    }

    @ViewBuilder
    func todaySentenceInput() -> some View {
        #if os(iOS)
        textInputAutocapitalization(.sentences)
        #else
        self
        #endif
    }

    @ViewBuilder
    func todayNumberKeyboard() -> some View {
        #if os(iOS)
        keyboardType(.numberPad)
        #else
        self
        #endif
    }

    @ViewBuilder
    func todayURLKeyboard() -> some View {
        #if os(iOS)
        keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
        #else
        self
        #endif
    }
}
