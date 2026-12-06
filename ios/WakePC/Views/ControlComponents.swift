import SwiftUI

// MARK: - Asymmetric Machine Control Deck (Hero Card)

struct MachineControlDeckView: View {
    let profile: PCProfile
    let theme: AppTheme
    let connectionStatus: ConnectionStatus
    let isDisplayAsleep: Bool
    let isWaking: Bool
    let route: NetworkRoute
    let geofenceEnabled: Bool
    let onPrimaryPowerTap: () -> Void

    @State private var pulse = false

    private var isOnlineAwake: Bool {
        connectionStatus == .connected && !isDisplayAsleep
    }

    private var isBusy: Bool {
        connectionStatus == .checking || isWaking
    }

    private var ledColor: Color {
        if isWaking { return theme.secondaryAccent }
        if isOnlineAwake { return theme.accentColor }
        if connectionStatus == .connected && isDisplayAsleep { return Color(hex: 0xF59E0B) }
        if connectionStatus == .checking { return Color(hex: 0xF59E0B) }
        return theme.mutedForeground
    }

    private var stateLabel: String {
        if isWaking { return L10n.tr("status_waking").uppercased() }
        if connectionStatus == .checking { return L10n.tr("status_checking").uppercased() }
        if isOnlineAwake { return L10n.tr("status_online").uppercased() }
        return L10n.tr("status_offline").uppercased()
    }

    var body: some View {
        HStack(spacing: 14) {
            // Left identity & telemetry badge column
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 6) {
                    Circle()
                        .fill(ledColor)
                        .frame(width: 8, height: 8)
                        .shadow(color: ledColor.opacity(0.75), radius: 5)
                    Text(stateLabel)
                        .font(.system(size: 11, weight: .bold, design: .monospaced))
                        .foregroundStyle(ledColor)

                    Spacer(minLength: 4)

                    HStack(spacing: 4) {
                        Image(systemName: route == .relay ? "lock.shield.fill" : "wifi")
                            .font(.system(size: 10, weight: .semibold))
                        Text(route == .relay ? "E2EE" : "LAN")
                            .font(.system(size: 10, weight: .bold, design: .monospaced))
                    }
                    .foregroundStyle(route == .relay ? theme.secondaryAccent : theme.mutedForeground)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(theme.surfaceElevated, in: Capsule())
                    .overlay(Capsule().stroke(theme.borderColor, lineWidth: 1))
                }

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 8) {
                        Image(systemName: profile.deviceType.sfSymbol)
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(theme.accentColor)
                        Text(profile.name)
                            .font(.system(size: 20, weight: .bold, design: .rounded))
                            .foregroundStyle(theme.foregroundColor)
                            .lineLimit(1)
                    }

                    Text("\(profile.ip):\(profile.apiPort)")
                        .font(.system(size: 12, weight: .medium, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                        .lineLimit(1)
                }

                HStack(spacing: 8) {
                    Text(profile.mac)
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 7, style: .continuous))

                    if geofenceEnabled {
                        Image(systemName: "location.fill")
                            .font(.caption2)
                            .foregroundStyle(theme.accentColor)
                            .padding(5)
                            .background(theme.accentColor.opacity(0.14), in: Circle())
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            // Right machined Ignition / Power switch
            Button(action: onPrimaryPowerTap) {
                VStack(spacing: 7) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 20, style: .continuous)
                            .stroke(theme.accentColor.opacity(isOnlineAwake || isWaking ? 0.5 : 0.22), lineWidth: 1.5)
                            .frame(width: 82, height: 82)
                            .scaleEffect(pulse && (isOnlineAwake || isWaking) ? 1.05 : 1.0)
                            .opacity(pulse && (isOnlineAwake || isWaking) ? 0.45 : 0.9)

                        RoundedRectangle(cornerRadius: 18, style: .continuous)
                            .fill(isOnlineAwake ? AnyShapeStyle(theme.surfaceElevated) : AnyShapeStyle(theme.gradient))
                            .frame(width: 72, height: 72)
                            .overlay(
                                RoundedRectangle(cornerRadius: 18, style: .continuous)
                                    .stroke(isOnlineAwake ? theme.accentColor.opacity(0.55) : Color.white.opacity(0.2), lineWidth: 1.2)
                            )
                            .shadow(color: theme.accentColor.opacity(isOnlineAwake ? 0.16 : 0.35), radius: 14, y: 6)

                        if isBusy {
                            ProgressView()
                                .tint(isOnlineAwake ? theme.accentColor : .white)
                                .scaleEffect(1.1)
                        } else {
                            Image(systemName: isOnlineAwake ? "power" : "bolt.fill")
                                .font(.system(size: 26, weight: .bold))
                                .foregroundStyle(isOnlineAwake ? theme.accentColor : .white)
                        }
                    }

                    Text(isOnlineAwake ? L10n.tr("action_shutdown") : L10n.tr("action_wake"))
                        .font(.system(size: 11, weight: .semibold, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                        .lineLimit(1)
                }
            }
            .buttonStyle(GlassPressButtonStyle())
        }
        .padding(16)
        .deckCard(theme, cornerRadius: 20)
        .onAppear {
            withAnimation(.easeInOut(duration: 2.2).repeatForever(autoreverses: true)) {
                pulse = true
            }
        }
    }
}

// MARK: - Precision Audio & Display Faders

struct VolumeControlView: View {
    @Binding var volume: Double
    @Binding var isMuted: Bool
    @Binding var isAdjusting: Bool
    let theme: AppTheme
    let supportsAudioOutputs: Bool
    let onCommitVolume: (Int) -> Void
    let onStep: (Bool) -> Void
    let onToggleMute: () -> Void
    let onOpenOutputs: () -> Void

    var body: some View {
        VStack(spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: isMuted ? "speaker.slash.fill" : "speaker.wave.2.fill")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(isMuted ? Color(hex: 0xEF4444) : theme.accentColor)
                Text(L10n.tr("control_volume"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(theme.foregroundColor)
                Spacer()
                Text(isMuted ? L10n.tr("volume_muted").uppercased() : "\(Int(volume))%")
                    .font(.system(size: 12, weight: .bold, design: .monospaced))
                    .foregroundStyle(isMuted ? Color(hex: 0xEF4444) : theme.foregroundColor)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 6, style: .continuous))

                if supportsAudioOutputs {
                    Button(action: onOpenOutputs) {
                        Image(systemName: "airplayaudio")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(theme.accentColor)
                            .frame(width: 28, height: 28)
                            .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                    }
                    .buttonStyle(GlassPressButtonStyle())
                }
            }

            HStack(spacing: 10) {
                Button(action: onToggleMute) {
                    Image(systemName: isMuted ? "speaker.slash.fill" : "speaker.wave.1.fill")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(isMuted ? Color(hex: 0xEF4444) : theme.foregroundColor)
                        .frame(width: 34, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())

                Button { onStep(false) } label: {
                    Image(systemName: "minus")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 30, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())

                Slider(value: $volume, in: 0...100, step: 1) { editing in
                    isAdjusting = editing
                    if !editing {
                        onCommitVolume(Int(volume))
                    }
                }
                .tint(isMuted ? Color(hex: 0xEF4444) : theme.accentColor)

                Button { onStep(true) } label: {
                    Image(systemName: "plus")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 30, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())
            }
        }
        .padding(14)
        .deckCard(theme)
    }
}

struct MicControlView: View {
    @Binding var micVolume: Double
    @Binding var isMicMuted: Bool
    @Binding var isAdjusting: Bool
    let theme: AppTheme
    let onCommitMicVolume: (Int) -> Void
    let onStep: (Bool) -> Void
    let onToggleMute: () -> Void
    let onOpenInputs: () -> Void

    var body: some View {
        VStack(spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: isMicMuted ? "mic.slash.fill" : "mic.fill")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(isMicMuted ? Color(hex: 0xEF4444) : theme.secondaryAccent)
                Text(L10n.tr("control_mic"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(theme.foregroundColor)
                Spacer()
                Text(isMicMuted ? L10n.tr("mic_muted").uppercased() : "\(Int(micVolume))%")
                    .font(.system(size: 12, weight: .bold, design: .monospaced))
                    .foregroundStyle(isMicMuted ? Color(hex: 0xEF4444) : theme.foregroundColor)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 6, style: .continuous))

                Button(action: onOpenInputs) {
                    Image(systemName: "airplayaudio")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(theme.secondaryAccent)
                        .frame(width: 28, height: 28)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())
            }

            HStack(spacing: 10) {
                Button(action: onToggleMute) {
                    Image(systemName: isMicMuted ? "mic.slash.fill" : "mic.fill")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(isMicMuted ? Color(hex: 0xEF4444) : theme.foregroundColor)
                        .frame(width: 34, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())

                Button { onStep(false) } label: {
                    Image(systemName: "minus")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 30, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())

                Slider(value: $micVolume, in: 0...100, step: 1) { editing in
                    isAdjusting = editing
                    if !editing {
                        onCommitMicVolume(Int(micVolume))
                    }
                }
                .tint(isMicMuted ? Color(hex: 0xEF4444) : theme.secondaryAccent)

                Button { onStep(true) } label: {
                    Image(systemName: "plus")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 30, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())
            }
        }
        .padding(14)
        .deckCard(theme)
    }
}

struct BrightnessControlView: View {
    @Binding var brightness: Double
    let theme: AppTheme
    let onCommit: (Int) -> Void
    let onStep: (Bool) -> Void

    var body: some View {
        VStack(spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: "sun.max.fill")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color(hex: 0xF59E0B))
                Text(L10n.tr("control_brightness"))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(theme.foregroundColor)
                Spacer()
                Text("\(Int(brightness))%")
                    .font(.system(size: 12, weight: .bold, design: .monospaced))
                    .foregroundStyle(theme.foregroundColor)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
            }

            HStack(spacing: 10) {
                Button { onStep(false) } label: {
                    Image(systemName: "sun.min")
                        .font(.subheadline)
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 34, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())

                Slider(value: $brightness, in: 0...100, step: 1) { editing in
                    if !editing {
                        onCommit(Int(brightness))
                    }
                }
                .tint(theme.accentColor)

                Button { onStep(true) } label: {
                    Image(systemName: "sun.max")
                        .font(.subheadline)
                        .foregroundStyle(theme.foregroundColor)
                        .frame(width: 34, height: 34)
                        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
                }
                .buttonStyle(GlassPressButtonStyle())
            }
        }
        .padding(14)
        .deckCard(theme)
    }
}

// MARK: - Media Transport Bar (Protocol v2)

struct MediaControlsView: View {
    let theme: AppTheme
    let supportsFullscreen: Bool
    let onAction: (String) -> Void

    var body: some View {
        HStack(spacing: 8) {
            mediaBtn("backward.fill", path: "/api/v1/media/prev")
            mediaBtn("playpause.fill", path: "/api/v1/media/play-pause", primary: true)
            mediaBtn("forward.fill", path: "/api/v1/media/next")
            if supportsFullscreen {
                mediaBtn("arrow.up.left.and.arrow.down.right", path: "/api/v1/media/fullscreen")
            }
        }
        .padding(8)
        .deckCard(theme)
    }

    private func mediaBtn(_ icon: String, path: String, primary: Bool = false) -> some View {
        Button {
            HapticService.shared.light()
            onAction(path)
        } label: {
            Image(systemName: icon)
                .font(.body.weight(.semibold))
                .foregroundStyle(primary ? theme.accentColor : theme.foregroundColor)
                .frame(maxWidth: .infinity)
                .frame(height: 42)
                .background(
                    primary ? theme.accentColor.opacity(0.14) : theme.surfaceElevated,
                    in: RoundedRectangle(cornerRadius: 11, style: .continuous)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .stroke(primary ? theme.accentColor.opacity(0.35) : theme.borderColor, lineWidth: 1)
                )
        }
        .buttonStyle(GlassPressButtonStyle())
    }
}

// MARK: - Instrument Telemetry Rack

struct TelemetryCardView: View {
    let cpuLoad: Double
    let ramLoad: Double
    let ramUsedGb: Double
    let ramTotalGb: Double
    let uptimeSeconds: Int
    let theme: AppTheme

    var body: some View {
        HStack(spacing: 8) {
            metricTile(
                title: "CPU",
                value: "\(Int(cpuLoad.rounded()))%",
                subtitle: L10n.tr("telemetry_cpu_load"),
                progress: cpuLoad / 100.0,
                barColor: theme.accentColor
            )
            metricTile(
                title: "RAM",
                value: "\(Int(ramLoad.rounded()))%",
                subtitle: String(format: "%.1f/%.0f GB", ramUsedGb, ramTotalGb),
                progress: ramLoad / 100.0,
                barColor: theme.secondaryAccent
            )
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 4) {
                    Text("UP")
                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                    Spacer(minLength: 2)
                    Text(formatUptime(uptimeSeconds))
                        .font(.system(size: 12, weight: .bold, design: .monospaced))
                        .foregroundStyle(theme.foregroundColor)
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                }
                GeometryReader { geo in
                    Capsule()
                        .fill(theme.accentColor.opacity(0.7))
                        .frame(width: geo.size.width, height: 4)
                }
                .frame(height: 4)
                HStack(spacing: 4) {
                    Circle()
                        .fill(theme.accentColor)
                        .frame(width: 5, height: 5)
                    Text(L10n.tr("status_online"))
                        .font(.system(size: 10, weight: .medium, design: .monospaced))
                        .foregroundStyle(theme.mutedForeground)
                        .lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding(10)
            .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(10)
        .deckCard(theme)
    }

    private func metricTile(title: String, value: String, subtitle: String, progress: Double, barColor: Color) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 4) {
                Text(title)
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .foregroundStyle(theme.mutedForeground)
                Spacer(minLength: 2)
                Text(value)
                    .font(.system(size: 12, weight: .bold, design: .monospaced))
                    .foregroundStyle(theme.foregroundColor)
                    .lineLimit(1)
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule()
                        .fill(theme.borderColor)
                        .frame(height: 4)
                    Capsule()
                        .fill(barColor)
                        .frame(width: geo.size.width * min(1.0, max(0.04, progress)), height: 4)
                }
            }
            .frame(height: 4)
            Text(subtitle)
                .font(.system(size: 10, weight: .medium, design: .monospaced))
                .foregroundStyle(theme.mutedForeground)
                .lineLimit(1)
                .minimumScaleFactor(0.75)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(10)
        .background(theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(theme.borderColor, lineWidth: 1))
    }

    private func formatUptime(_ seconds: Int) -> String {
        let days = seconds / 86400
        let hours = (seconds % 86400) / 3600
        let mins = (seconds % 3600) / 60
        if days > 0 { return "\(days)d \(hours)h" }
        if hours > 0 { return "\(hours)h \(mins)m" }
        return "\(mins)m"
    }
}

// MARK: - Hardware Status Toast

struct ToastView: View {
    let message: String
    let isError: Bool

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: isError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                .foregroundStyle(isError ? Color(hex: 0xEF4444) : Color(hex: 0x10B981))
            Text(message)
                .font(.subheadline.weight(.semibold))
                .lineLimit(2)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 11)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke((isError ? Color(hex: 0xEF4444) : Color(hex: 0x10B981)).opacity(0.45), lineWidth: 1)
        )
        .shadow(color: .black.opacity(0.22), radius: 14, y: 6)
    }
}
