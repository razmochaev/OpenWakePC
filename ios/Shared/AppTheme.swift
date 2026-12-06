import SwiftUI

/// OpenWakePC Precision Industrial Hardware Deck Design System (Folio / OKLCH-derived).
/// 6 curated high-contrast themes with semantic surface, border, and signal tokens.
public struct AppTheme: Identifiable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let tagline: String
    public let colors: [Color]
    public let accentColor: Color
    public let secondaryAccent: Color
    public let backgroundColor: Color
    public let backgroundEndColor: Color
    public let surfaceColor: Color
    public let surfaceElevated: Color
    public let borderColor: Color
    public let foregroundColor: Color
    public let mutedForeground: Color
    public let backgroundIsLight: Bool

    public var gradient: LinearGradient {
        LinearGradient(colors: colors, startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    public static let defaultId = "slate_studio"

    public static let all: [AppTheme] = [
        AppTheme(
            id: "slate_studio",
            name: "Slate Studio",
            tagline: "Anodized graphite & signal emerald",
            colors: [Color(hex: 0x10B981), Color(hex: 0x06B6D4)],
            accentColor: Color(hex: 0x10B981),
            secondaryAccent: Color(hex: 0x22D3EE),
            backgroundColor: Color(hex: 0x0B0F16),
            backgroundEndColor: Color(hex: 0x121925),
            surfaceColor: Color(hex: 0x151D2A),
            surfaceElevated: Color(hex: 0x1B2536),
            borderColor: Color(hex: 0x2A364B),
            foregroundColor: Color(hex: 0xF4F7FB),
            mutedForeground: Color(hex: 0x94A3B8),
            backgroundIsLight: false
        ),
        AppTheme(
            id: "paper_mono",
            name: "Paper Mono",
            tagline: "Architectural alabaster & cobalt ink",
            colors: [Color(hex: 0x1D4ED8), Color(hex: 0x0284C7)],
            accentColor: Color(hex: 0x1D4ED8),
            secondaryAccent: Color(hex: 0x0284C7),
            backgroundColor: Color(hex: 0xF6F5F0),
            backgroundEndColor: Color(hex: 0xECEAE2),
            surfaceColor: Color(hex: 0xFFFFFF),
            surfaceElevated: Color(hex: 0xF2F0E9),
            borderColor: Color(hex: 0xDDDAD0),
            foregroundColor: Color(hex: 0x14181F),
            mutedForeground: Color(hex: 0x5B6472),
            backgroundIsLight: true
        ),
        AppTheme(
            id: "copper_deck",
            name: "Copper Deck",
            tagline: "Matte obsidian & brushed amber",
            colors: [Color(hex: 0xE07A3C), Color(hex: 0xF59E0B)],
            accentColor: Color(hex: 0xE07A3C),
            secondaryAccent: Color(hex: 0xF59E0B),
            backgroundColor: Color(hex: 0x130F0D),
            backgroundEndColor: Color(hex: 0x1D1613),
            surfaceColor: Color(hex: 0x1F1815),
            surfaceElevated: Color(hex: 0x2A211C),
            borderColor: Color(hex: 0x3D3029),
            foregroundColor: Color(hex: 0xFAF6F0),
            mutedForeground: Color(hex: 0xB3A296),
            backgroundIsLight: false
        ),
        AppTheme(
            id: "nordic_frost",
            name: "Nordic Frost",
            tagline: "Glacial mist & fjord teal",
            colors: [Color(hex: 0x0F766E), Color(hex: 0x0891B2)],
            accentColor: Color(hex: 0x0F766E),
            secondaryAccent: Color(hex: 0x0891B2),
            backgroundColor: Color(hex: 0xEFF5F8),
            backgroundEndColor: Color(hex: 0xE1ECF2),
            surfaceColor: Color(hex: 0xFFFFFF),
            surfaceElevated: Color(hex: 0xEBF3F7),
            borderColor: Color(hex: 0xCDDDE6),
            foregroundColor: Color(hex: 0x0F172A),
            mutedForeground: Color(hex: 0x475569),
            backgroundIsLight: true
        ),
        AppTheme(
            id: "cobalt_forge",
            name: "Cobalt Forge",
            tagline: "Naval steel & telemetry blue",
            colors: [Color(hex: 0x3B82F6), Color(hex: 0x38BDF8)],
            accentColor: Color(hex: 0x3B82F6),
            secondaryAccent: Color(hex: 0x38BDF8),
            backgroundColor: Color(hex: 0x090E1A),
            backgroundEndColor: Color(hex: 0x101A30),
            surfaceColor: Color(hex: 0x131F36),
            surfaceElevated: Color(hex: 0x1A2945),
            borderColor: Color(hex: 0x283B5E),
            foregroundColor: Color(hex: 0xF8FAFC),
            mutedForeground: Color(hex: 0x94A3B8),
            backgroundIsLight: false
        ),
        AppTheme(
            id: "phosphor_raw",
            name: "Phosphor Raw",
            tagline: "OLED carbon & terminal green",
            colors: [Color(hex: 0x22C55E), Color(hex: 0x10B981)],
            accentColor: Color(hex: 0x22C55E),
            secondaryAccent: Color(hex: 0x34D399),
            backgroundColor: Color(hex: 0x050708),
            backgroundEndColor: Color(hex: 0x0B1012),
            surfaceColor: Color(hex: 0x0E1517),
            surfaceElevated: Color(hex: 0x141F22),
            borderColor: Color(hex: 0x213430),
            foregroundColor: Color(hex: 0xECFDF5),
            mutedForeground: Color(hex: 0x7A9B8E),
            backgroundIsLight: false
        ),
    ]

    public static func theme(for id: String) -> AppTheme {
        all.first(where: { $0.id == id }) ?? all[0]
    }
}

public extension Color {
    init(hex: UInt32, alpha: Double = 1.0) {
        let r = Double((hex >> 16) & 0xFF) / 255.0
        let g = Double((hex >> 8) & 0xFF) / 255.0
        let b = Double(hex & 0xFF) / 255.0
        self.init(.sRGB, red: r, green: g, blue: b, opacity: alpha)
    }
}

/// Subtle architectural hardware backdrop with disciplined radial glow and crisp precision grid accent.
public struct ThemeBackdrop: View {
    public let theme: AppTheme

    public init(theme: AppTheme) {
        self.theme = theme
    }

    public var body: some View {
        ZStack {
            LinearGradient(
                colors: [theme.backgroundColor, theme.backgroundEndColor],
                startPoint: .top,
                endPoint: .bottom
            )

            RadialGradient(
                colors: [theme.accentColor.opacity(theme.backgroundIsLight ? 0.08 : 0.14), .clear],
                center: .topTrailing,
                startRadius: 20,
                endRadius: 360
            )

            RadialGradient(
                colors: [theme.secondaryAccent.opacity(theme.backgroundIsLight ? 0.05 : 0.08), .clear],
                center: .bottomLeading,
                startRadius: 10,
                endRadius: 300
            )
        }
        .ignoresSafeArea()
    }
}

/// Tactile hardware deck card modifier with consistent radius and hairline border.
public struct DeckCardModifier: ViewModifier {
    let theme: AppTheme
    let cornerRadius: CGFloat
    let elevated: Bool

    public func body(content: Content) -> some View {
        content
            .background(
                (elevated ? theme.surfaceElevated : theme.surfaceColor),
                in: RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
            )
            .overlay(
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .stroke(theme.borderColor, lineWidth: 1)
            )
    }
}

public extension View {
    func deckCard(_ theme: AppTheme, cornerRadius: CGFloat = 16, elevated: Bool = false) -> some View {
        modifier(DeckCardModifier(theme: theme, cornerRadius: cornerRadius, elevated: elevated))
    }
}

/// Crisp tactile press feedback without overly bouncy glass bloat.
public struct GlassPressButtonStyle: ButtonStyle {
    public init() {}

    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : 1.0)
            .opacity(configuration.isPressed ? 0.86 : 1.0)
            .animation(.easeOut(duration: 0.14), value: configuration.isPressed)
    }
}
