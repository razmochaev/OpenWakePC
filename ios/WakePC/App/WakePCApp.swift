import SwiftUI

@main
struct WakePCApp: App {
    @UIApplicationDelegateAdaptor(PushAppDelegate.self) private var pushDelegate
    @AppStorage("appearanceOverride") private var appearanceOverride: String = "system"
    @AppStorage("selectedTheme") private var selectedThemeId: String = AppTheme.defaultId

    @State private var showSplash = true
    @State private var incomingQRCode: PCQRCode?

    var body: some Scene {
        WindowGroup {
            ZStack {
                ContentView(incomingQRCode: $incomingQRCode)
                    .preferredColorScheme(resolvedColorScheme)
                    .onOpenURL { url in
                        if let qr = PCQRCode.parse(from: url.absoluteString) {
                            incomingQRCode = qr
                        }
                    }

                if showSplash {
                    SplashScreenView(theme: AppTheme.theme(for: selectedThemeId))
                        .transition(.opacity)
                        .zIndex(1)
                }
            }
            .task {
                WatchSyncService.shared.activate()
                try? await Task.sleep(nanoseconds: 520_000_000)
                withAnimation(.easeOut(duration: 0.32)) {
                    showSplash = false
                }
            }
        }
    }

    private var resolvedColorScheme: ColorScheme? {
        switch appearanceOverride {
        case "light": return .light
        case "dark": return .dark
        default: return nil
        }
    }
}

struct SplashScreenView: View {
    let theme: AppTheme
    @State private var scale: CGFloat = 0.90

    var body: some View {
        ZStack {
            ThemeBackdrop(theme: theme)
            VStack(spacing: 18) {
                ZStack {
                    RoundedRectangle(cornerRadius: 24, style: .continuous)
                        .fill(theme.surfaceColor)
                        .frame(width: 92, height: 92)
                        .overlay(
                            RoundedRectangle(cornerRadius: 24, style: .continuous)
                                .stroke(theme.accentColor.opacity(0.45), lineWidth: 1.5)
                        )
                        .shadow(color: theme.accentColor.opacity(0.28), radius: 22, y: 10)

                    Image(systemName: "power")
                        .font(.system(size: 38, weight: .bold))
                        .foregroundStyle(theme.gradient)
                }
                .scaleEffect(scale)

                VStack(spacing: 6) {
                    Text("OpenWakePC")
                        .font(.system(size: 26, weight: .bold, design: .rounded))
                        .foregroundStyle(theme.foregroundColor)

                    Text(L10n.tr("splash_subtitle_free"))
                        .font(.system(size: 12, weight: .medium, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                }
            }
        }
        .onAppear {
            withAnimation(.spring(response: 0.5, dampingFraction: 0.76)) {
                scale = 1.0
            }
        }
    }
}
