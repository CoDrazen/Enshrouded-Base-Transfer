Option Explicit

Dim files, shell, root, launcher
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
If Not files.FileExists(files.BuildPath(root, "runtime\windows\pythonw.exe")) And _
   Not files.FileExists(files.BuildPath(root, ".venv\Scripts\pythonw.exe")) Then
    MsgBox "See Run from a Git clone in README.md, or extract the portable ZIP.", vbInformation, "Enshrouded Base Transfer"
    WScript.Quit 1
End If
Set shell = CreateObject("WScript.Shell")
launcher = files.BuildPath(root, "run.bat")
shell.Run """" & launcher & """", 0, False
