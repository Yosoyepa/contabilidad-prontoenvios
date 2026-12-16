// Contabilidad.exe: abre el programa de contabilidad (EU Logistica del Sur).
//
// Solo hace una cosa: ejecuta  programa\runtime\python\pythonw.exe programa\run.py --ventana  y termina.
// Todo lo demas (una sola copia abierta, servidor, ventana propia, accesos directos) lo hace app\ventana.py,
// que corre con pythonw.exe, firmado por la Python Software Foundation.
//
// Se compila con el compilador de C# que trae Windows (ver construir.ps1): C# 5, .NET Framework 4.x.
// Parametro --comprobar: sale enseguida con 0 (construir.ps1 lo usa para saber si Windows permite abrirlo).

using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("Contabilidad")]
[assembly: AssemblyDescription("Contabilidad de oficina: caja diaria, ingresos y egresos")]
[assembly: AssemblyCompany("EU Logística del Sur")]
[assembly: AssemblyProduct("Contabilidad")]
[assembly: AssemblyCopyright("EU Logística del Sur")]
[assembly: AssemblyVersion("2.0.0.0")]
[assembly: AssemblyFileVersion("2.0.0.0")]

namespace ContabilidadEU
{
    static class Programa
    {
        [STAThread]
        static int Main(string[] args)
        {
            foreach (string a in args)
                if (string.Equals(a, "--comprobar", StringComparison.OrdinalIgnoreCase)) return 0;

            string carpetaExe = Path.GetDirectoryName(Application.ExecutablePath);
            string programa = null;
            foreach (string c in new string[] { Path.Combine(carpetaExe, "programa"), carpetaExe })
            {
                if (File.Exists(Path.Combine(c, "run.py")) && Directory.Exists(Path.Combine(c, "app"))) { programa = c; break; }
            }
            string pythonw = programa == null ? null : Path.Combine(programa, "runtime", "python", "pythonw.exe");
            if (programa == null || !File.Exists(pythonw))
            {
                MessageBox.Show(
                    "No se encontraron los archivos del programa junto a Contabilidad.exe.\n\n" +
                    "Contabilidad.exe debe quedarse dentro de la carpeta del programa, junto a la carpeta \"programa\". " +
                    "Para abrirlo desde el Escritorio use el acceso directo «Contabilidad»; si quiere mover el programa, " +
                    "mueva la carpeta entera.",
                    "Contabilidad", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }

            StringBuilder argumentos = new StringBuilder();
            argumentos.Append('"').Append(Path.Combine(programa, "run.py")).Append("\" --ventana");
            foreach (string a in args)
            {
                if (a.IndexOfAny(new char[] { '"', ' ' }) >= 0) argumentos.Append(" \"").Append(a.Replace("\"", "")).Append('"');
                else argumentos.Append(' ').Append(a);
            }
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(pythonw, argumentos.ToString());
                psi.WorkingDirectory = programa;
                psi.UseShellExecute = false;
                Process.Start(psi);
                return 0;
            }
            catch (Exception e)
            {
                MessageBox.Show("No se pudo abrir Contabilidad.\n\n" + e.Message, "Contabilidad", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 3;
            }
        }
    }
}
