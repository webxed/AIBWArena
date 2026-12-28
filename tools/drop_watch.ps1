# Автодроп: следит за окнами игры и жмёт "Drop Players" в диалоге
# "Waiting for players: ...", чтобы трансляция не вставала.
#
#   pwsh -File drop_watch.ps1
#
# Запускать отдельным процессом (не зависит от сессии).

Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class DropWatch {
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr p);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint procId);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  public delegate bool EnumProc(IntPtr h, IntPtr p);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L,T,R,B; }
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X,Y; }

  public static System.Collections.Generic.List<IntPtr> GameWindows() {
    var list = new System.Collections.Generic.List<IntPtr>();
    EnumWindows((h, p) => {
      if (!IsWindowVisible(h)) return true;
      uint pid; GetWindowThreadProcessId(h, out pid);
      try {
        var proc = System.Diagnostics.Process.GetProcessById((int)pid);
        if (proc.ProcessName != "StarCraft") return true;
      } catch { return true; }
      RECT r; if (!GetWindowRect(h, out r)) return true;
      if (r.R - r.L < 400 || r.B - r.T < 400) return true;
      list.Add(h);
      return true;
    }, IntPtr.Zero);
    return list;
  }

  public static int WindowLeft(IntPtr h) { RECT r; GetWindowRect(h, out r); return r.L; }
  public static int WindowTop(IntPtr h) { RECT r; GetWindowRect(h, out r); return r.T; }
  public static int WindowWidth(IntPtr h) { RECT r; GetWindowRect(h, out r); return r.R - r.L; }
  public static int WindowHeight(IntPtr h) { RECT r; GetWindowRect(h, out r); return r.B - r.T; }

  public static int ClientX(IntPtr h) { POINT p = new POINT(); ClientToScreen(h, ref p); return p.X; }
  public static int ClientY(IntPtr h) { POINT p = new POINT(); ClientToScreen(h, ref p); return p.Y; }

  public static void Click(IntPtr hwnd, int cx, int cy) {
    SetForegroundWindow(hwnd);
    POINT p = new POINT { X = cx, Y = cy };
    ClientToScreen(hwnd, ref p);
    SetCursorPos(p.X, p.Y);
    System.Threading.Thread.Sleep(120);
    mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero); // LEFTDOWN
    System.Threading.Thread.Sleep(60);
    mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero); // LEFTUP
  }
}
'@

$logDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'drop_watch.log'

function Test-DropDialog([IntPtr]$hwnd) {
    $w = [DropWatch]::WindowWidth($hwnd)
    $h = [DropWatch]::WindowHeight($hwnd)
    if ($w -lt 400 -or $h -lt 400) { return $false }
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $hdc = $g.GetHdc()
    [DropWatch]::PrintWindow($hwnd, $hdc, 2) | Out-Null
    $g.ReleaseHdc($hdc)
    $g.Dispose()
    try {
        # Кнопка "Drop Players" подсвечена синей полосой на y=340 (окно 650x520)
        foreach ($x in 260, 300, 325, 350) {
            $c = $bmp.GetPixel($x, 340)
            if ($c.R -gt 70 -or $c.G -gt 70 -or $c.B -lt 150) { return $false }
        }
        return $true
    } finally {
        $bmp.Dispose()
    }
}

"=== автодроп начат $(Get-Date -Format 'HH:mm:ss') ===" | Add-Content -LiteralPath $log -Encoding utf8

while ($true) {
    foreach ($hwnd in [DropWatch]::GameWindows()) {
        if (Test-DropDialog $hwnd) {
            $left = [DropWatch]::WindowLeft($hwnd)
            $top = [DropWatch]::WindowTop($hwnd)
            $cx = 325 - ([DropWatch]::ClientX($hwnd) - $left)
            $cy = 340 - ([DropWatch]::ClientY($hwnd) - $top)
            [DropWatch]::Click($hwnd, $cx, $cy)
            "Диалог дропа: окно $hwnd -> клик ($cx,$cy) $(Get-Date -Format 'HH:mm:ss')" |
                Add-Content -LiteralPath $log -Encoding utf8
            Start-Sleep -Milliseconds 400
        }
    }
    Start-Sleep -Seconds 1
}

