/*
 * Veritas-RAG Curated Document Security Ruleset (v1.0.0)
 * License: BSD-3-Clause (in-house authored for Veritas-RAG)
 * Target: YARA-X >= 1.25.0
 */

rule Veritas_EICAR_Standard_Test_File
{
    meta:
        description = "Detects the standard EICAR antivirus test signature"
        severity = "high"
        category = "test_signature"
    strings:
        $eicar = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*" ascii
    condition:
        $eicar
}

rule Veritas_Embedded_PE_Or_ELF_Payload
{
    meta:
        description = "Detects embedded Windows PE or Linux ELF executable headers inside uploaded documents"
        severity = "high"
        category = "executable_payload"
    strings:
        $mz = "MZ"
        $pe = "PE\x00\x00"
        $elf = { 7F 45 4C 46 }
    condition:
        ($mz at 0 and $pe in (0..1024)) or ($elf at 0) or ($mz in (0..4096) and $pe in (0..8192))
}

rule Veritas_Suspicious_Command_Dropper
{
    meta:
        description = "Detects high-confidence command execution or encoded PowerShell dropper strings"
        severity = "high"
        category = "script_dropper"
    strings:
        $ps_enc1 = "-EncodedCommand" nocase ascii wide
        $ps_enc2 = "-enc " nocase ascii wide
        $ps_b64 = "FromBase64String" nocase ascii wide
        $ps_iex = "Invoke-Expression" nocase ascii wide
        $wscript = "WScript.Shell" nocase ascii wide
        $shell_app = "Shell.Application" nocase ascii wide
        $mshta = "mshta.exe" nocase ascii wide
        $cmd_c = "cmd.exe /c" nocase ascii wide
        $activex = "ActiveXObject(" nocase ascii wide
    condition:
        ($ps_enc1 and $ps_b64) or ($ps_enc2 and $ps_b64) or ($ps_iex and $ps_b64) or $wscript or $shell_app or $mshta or $cmd_c or $activex
}

rule Veritas_Office_DDE_Exploit_Pattern
{
    meta:
        description = "Detects Office Dynamic Data Exchange (DDEAUTO / DDE) command execution payloads"
        severity = "high"
        category = "office_dde"
    strings:
        $ddeauto = "DDEAUTO" nocase ascii wide
        $dde_cmd = /DDE\s+"?(cmd|powershell|mshta|wscript|cscript)/ nocase ascii wide
    condition:
        $ddeauto or $dde_cmd
}

rule Veritas_HTML_Eval_Atob_Obfuscation
{
    meta:
        description = "Detects obfuscated base64 eval droppers in HTML/XML documents"
        severity = "medium"
        category = "obfuscated_script"
    strings:
        $eval_atob = /eval\s*\(\s*atob\s*\(/ nocase ascii
    condition:
        $eval_atob
}
