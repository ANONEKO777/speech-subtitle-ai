; One question on the uninstall page: Tauri's "delete application data" tick box, worded (see
; lang-*.nsh) as also deleting the downloaded models, runtimes and projects. Unticked by default.
; Tauri skips the tick box on updates and silent runs leave it unticked, so neither deletes data.
!include LogicLib.nsh

; Set when a link under the folder to delete could not be removed.
Var VstLinkKept

; Removes every junction and folder link at or under the folder on the stack, and nothing they
; point at. `RMDir /r` goes through them (NSIS never looks for the reparse attribute while it
; deletes), so a models folder the person had linked elsewhere would be emptied there.
; `UN` is "un." for the copy the uninstaller calls.
!macro VST_FOLDER_LINKS_FUNCTION UN
Function ${UN}VstRemoveFolderLinks
  Exch $0 ; the folder
  Push $1 ; the search handle
  Push $2 ; a name in the folder
  Push $3 ; the attributes
  System::Call 'kernel32::GetFileAttributes(t r0) i .r3'
  ${If} $3 <> -1
    IntOp $2 $3 & 0x400 ; FILE_ATTRIBUTE_REPARSE_POINT
    IntOp $3 $3 & 0x10 ; FILE_ATTRIBUTE_DIRECTORY
    ${If} $3 <> 0
      ${If} $2 <> 0
        ClearErrors
        RMDir "$0" ; without /r: the link itself
        ${If} ${Errors}
          StrCpy $VstLinkKept 1
        ${EndIf}
      ${Else}
        FindFirst $1 $2 "$0\*.*"
        ${DoWhile} $2 != ""
          ${If} $2 != "."
          ${AndIf} $2 != ".."
            Push "$0\$2"
            Call ${UN}VstRemoveFolderLinks
          ${EndIf}
          FindNext $1 $2
        ${Loop}
        FindClose $1
      ${EndIf}
    ${EndIf}
  ${EndIf}
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd
!macroend

; Deletes a folder and what is in it, without leaving it through a link. When a link cannot be
; removed, the whole folder stays.
!macro VST_DELETE_FOLDER UN FOLDER
  StrCpy $VstLinkKept 0
  Push "${FOLDER}"
  Call ${UN}VstRemoveFolderLinks
  ${If} $VstLinkKept = 0
    RMDir /r "${FOLDER}"
  ${EndIf}
!macroend

!insertmacro VST_FOLDER_LINKS_FUNCTION "un."

!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    !insertmacro VST_DELETE_FOLDER "un." "$LOCALAPPDATA\video-subtitle-translator"
  ${EndIf}
!macroend
