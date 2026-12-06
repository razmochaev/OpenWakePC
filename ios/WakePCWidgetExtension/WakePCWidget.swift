import SwiftUI
import WidgetKit

struct WakePCEntry: TimelineEntry {
    let date: Date
    let profile: PCProfile?
    let isOnline: Bool
}

struct WakePCProvider: AppIntentTimelineProvider {
    func placeholder(in context: Context) -> WakePCEntry {
        WakePCEntry(
            date: Date(),
            profile: PCProfile(name: "Workstation", emoji: "🖥️", mac: "AA:BB:CC:DD:EE:FF", ip: "192.168.1.50"),
            isOnline: true
        )
    }

    func snapshot(for configuration: SelectPCIntent, in context: Context) async -> WakePCEntry {
        await buildEntry(for: configuration)
    }

    func timeline(for configuration: SelectPCIntent, in context: Context) async -> Timeline<WakePCEntry> {
        let entry = await buildEntry(for: configuration)
        let nextRefresh = Calendar.current.date(byAdding: .minute, value: 15, to: Date()) ?? Date().addingTimeInterval(900)
        return Timeline(entries: [entry], policy: .after(nextRefresh))
    }

    private func buildEntry(for configuration: SelectPCIntent) async -> WakePCEntry {
        let profiles = SharedStorage.shared.loadProfiles()
        let selected: PCProfile?
        if let chosenId = configuration.computer?.id {
            selected = profiles.first(where: { $0.id == chosenId }) ?? SharedStorage.shared.selectedProfile()
        } else {
            selected = SharedStorage.shared.selectedProfile()
        }

        let online: Bool
        if let profile = selected {
            online = SharedStorage.shared.isOnlineCached(forProfileId: profile.id).online
        } else {
            online = false
        }
        return WakePCEntry(date: Date(), profile: selected, isOnline: online)
    }
}

struct WakePCWidget: Widget {
    let kind: String = "WakePCWidget"

    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: kind, intent: SelectPCIntent.self, provider: WakePCProvider()) { entry in
            WakePCWidgetEntryView(entry: entry)
                .containerBackground(for: .widget) {
                    LinearGradient(
                        colors: [Color(hex: 0x0B0F16), Color(hex: 0x131B28)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                }
        }
        .configurationDisplayName("OpenWakePC")
        .description("Wake, sleep, restart, or shut down your computer directly from the Home Screen.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}

struct WakePCWidgetEntryView: View {
    @Environment(\.widgetFamily) private var family
    let entry: WakePCEntry

    private let emerald = Color(hex: 0x10B981)
    private let cyan = Color(hex: 0x22D3EE)
    private let surface = Color(hex: 0x161F2E)
    private let border = Color(hex: 0x293549)
    private let muted = Color(hex: 0x94A3B8)

    var body: some View {
        if let profile = entry.profile {
            switch family {
            case .systemSmall:
                smallView(profile: profile)
            case .systemMedium:
                mediumView(profile: profile)
            default:
                largeView(profile: profile)
            }
        } else {
            VStack(spacing: 8) {
                Image(systemName: "desktopcomputer")
                    .font(.title2)
                    .foregroundStyle(emerald)
                Text("Add a PC in OpenWakePC")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.white)
                    .multilineTextAlignment(.center)
            }
        }
    }

    private func statusPill(_ online: Bool) -> some View {
        HStack(spacing: 5) {
            Circle()
                .fill(online ? emerald : muted)
                .frame(width: 6, height: 6)
            Text(online ? "ONLINE" : "OFFLINE")
                .font(.system(size: 9.5, weight: .bold, design: .monospaced))
                .foregroundStyle(online ? emerald : muted)
        }
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(surface, in: Capsule())
        .overlay(Capsule().stroke(border, lineWidth: 1))
    }

    private func smallView(profile: PCProfile) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Image(systemName: profile.deviceType.sfSymbol)
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(emerald)
                Spacer()
                Circle()
                    .fill(entry.isOnline ? emerald : muted)
                    .frame(width: 8, height: 8)
            }

            VStack(alignment: .leading, spacing: 2) {
                Text(profile.name)
                    .font(.system(.subheadline, design: .rounded).bold())
                    .foregroundStyle(.white)
                    .lineLimit(1)
                Text(profile.ip)
                    .font(.system(size: 10, design: .monospaced))
                    .foregroundStyle(muted)
                    .lineLimit(1)
            }

            Spacer(minLength: 2)

            Button(intent: WakeFromWidgetIntent(profileId: profile.id)) {
                HStack(spacing: 6) {
                    Image(systemName: "bolt.fill")
                    Text("Wake")
                }
                .font(.caption.weight(.bold))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 9)
                .background(
                    LinearGradient(colors: [emerald, cyan], startPoint: .leading, endPoint: .trailing),
                    in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                )
                .foregroundStyle(Color(hex: 0x051410))
            }
            .buttonStyle(.plain)
        }
    }

    private func mediumView(profile: PCProfile) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: profile.deviceType.sfSymbol)
                    .foregroundStyle(emerald)
                Text(profile.name)
                    .font(.system(.headline, design: .rounded).bold())
                    .foregroundStyle(.white)
                    .lineLimit(1)
                Spacer()
                statusPill(entry.isOnline)
            }

            HStack(spacing: 8) {
                Button(intent: WakeFromWidgetIntent(profileId: profile.id)) {
                    widgetKey(icon: "bolt.fill", title: "Wake", tint: emerald)
                }
                .buttonStyle(.plain)

                Button(intent: SleepFromWidgetIntent(profileId: profile.id)) {
                    widgetKey(icon: "moon.zzz.fill", title: "Sleep", tint: cyan)
                }
                .buttonStyle(.plain)

                Button(intent: ShutdownFromWidgetIntent(profileId: profile.id)) {
                    widgetKey(icon: "power", title: "Off", tint: Color(hex: 0xEF4444))
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func largeView(profile: PCProfile) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            mediumView(profile: profile)
            HStack(spacing: 8) {
                Button(intent: RestartFromWidgetIntent(profileId: profile.id)) {
                    widgetKey(icon: "arrow.clockwise", title: "Restart", tint: Color(hex: 0xF59E0B))
                }
                .buttonStyle(.plain)
            }
            Spacer()
            HStack {
                Text("\(profile.deviceType.displayName.uppercased()) • \(profile.ip):\(profile.apiPort)")
                    .font(.system(size: 10.5, design: .monospaced))
                    .foregroundStyle(muted)
                Spacer()
                Text("v2")
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .foregroundStyle(emerald)
            }
        }
    }

    private func widgetKey(icon: String, title: String, tint: Color) -> some View {
        VStack(spacing: 5) {
            Image(systemName: icon)
                .font(.body.weight(.bold))
            Text(title)
                .font(.system(size: 10.5, weight: .semibold, design: .monospaced))
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 12)
        .background(surface, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(tint.opacity(0.35), lineWidth: 1))
        .foregroundStyle(tint)
    }
}

// MARK: - Lock Screen Widget

struct WakePCLockScreenWidget: Widget {
    let kind: String = "WakePCLockScreenWidget"

    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: kind, intent: SelectPCIntent.self, provider: WakePCProvider()) { entry in
            if let profile = entry.profile {
                Button(intent: WakeFromWidgetIntent(profileId: profile.id)) {
                    VStack(spacing: 4) {
                        Image(systemName: "power")
                            .font(.headline)
                        Text(profile.name)
                            .font(.caption2)
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.plain)
                .containerBackground(.clear, for: .widget)
            } else {
                Image(systemName: "power")
                    .containerBackground(.clear, for: .widget)
            }
        }
        .configurationDisplayName("Quick Wake")
        .description("Wake your PC directly from the Lock Screen.")
        .supportedFamilies([.accessoryCircular, .accessoryRectangular])
    }
}
