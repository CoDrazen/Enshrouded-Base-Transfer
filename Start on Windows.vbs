Option Explicit

Dim files, shell, launcher
Set files = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
launcher = files.BuildPath(files.GetParentFolderName(WScript.ScriptFullName), "run.bat")
shell.Run """" & launcher & """", 0, False
