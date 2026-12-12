Set objShell = CreateObject("WScript.Shell")
strPath = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
strVenvPythonW = strPath & "\.venv\Scripts\pythonw.exe"
strExe = strPath & "\dist\RocketRaccoon\RocketRaccoon.exe"

If CreateObject("Scripting.FileSystemObject").FileExists(strExe) Then
    objShell.Run """" & strExe & """", 1, False
ElseIf CreateObject("Scripting.FileSystemObject").FileExists(strVenvPythonW) Then
    objShell.Run """" & strVenvPythonW & """ """ & strPath & "\main.py""", 0, False
Else
    objShell.Run "powershell -ExecutionPolicy Bypass -File """ & strPath & "\installer\install.ps1""", 1, False
End If
