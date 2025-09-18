import os
import subprocess
import fitz  # PyMuPDF
import pickle
import io

# Imports para as bibliotecas do Google
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

# --- Configurações do Google (Fluxo OAuth 2.0) ---
CREDENTIALS_FILE = 'credentials.json'
TOKEN_PICKLE_FILE = 'token.pickle'
SCOPES = ['https://www.googleapis.com/auth/drive', 'https://www.googleapis.com/auth/documents']
GOOGLE_DRIVE_FOLDER_ID = '16mcVyCJrwOWNoEgToYfuUf0D0vnCmbcc' 

# --- Funções do Google API ---

def get_google_services():
    """
    Cria e retorna os serviços autenticados para o Drive e Docs.
    Lida com o fluxo de autorização OAuth 2.0 via console manual.
    """
    creds = None
    if os.path.exists(TOKEN_PICKLE_FILE):
        with open(TOKEN_PICKLE_FILE, 'rb') as token:
            creds = pickle.load(token)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                CREDENTIALS_FILE,
                SCOPES,
                redirect_uri='http://localhost' 
            )
            
            auth_url, _ = flow.authorization_url(prompt='consent')
            print('Por favor, acesse esta URL para autorizar a aplicação:')
            print(auth_url)
            
            code = input('Cole o código de autorização que você recebeu do Google aqui: ')
            flow.fetch_token(code=code)
            creds = flow.credentials
        
        with open(TOKEN_PICKLE_FILE, 'wb') as token:
            pickle.dump(creds, token)

    try:
        drive_service = build('drive', 'v3', credentials=creds)
        docs_service = build('docs', 'v1', credentials=creds)
        return drive_service, docs_service
    except Exception as e:
        print(f"Erro ao construir serviços do Google: {e}")
        return None, None

def upload_to_drive(drive_service, filepath, mimetype):
    """Faz o upload de um arquivo para o Google Drive e retorna o ID do arquivo."""
    try:
        file_metadata = {
            'name': os.path.basename(filepath),
            'parents': [GOOGLE_DRIVE_FOLDER_ID]
        }
        media = MediaFileUpload(filepath, mimetype=mimetype)
        file = drive_service.files().create(body=file_metadata, media_body=media, fields='id', supportsAllDrives=True).execute()
        return file.get('id')
    except Exception as e:
        print(f"Erro ao fazer upload para o Drive: {e}")
        return None

def create_google_doc_from_upload(drive_service, drive_file_id):
    """Converte um arquivo upado no Drive para o formato Google Docs."""
    try:
        copied_file = {'mimeType': 'application/vnd.google-apps.document', 'parents': [GOOGLE_DRIVE_FOLDER_ID]}
        file = drive_service.files().copy(fileId=drive_file_id, body=copied_file, supportsAllDrives=True).execute()
        return file.get('id')
    except Exception as e:
        print(f"Erro ao converter para Google Doc: {e}")
        return None

def get_red_phrases_from_google_doc(docs_service, document_id):
    """
    Extrai frases com texto vermelho de um Google Doc, com detecção de cor aprimorada.
    """
    try:
        phrases = []
        document = docs_service.documents().get(documentId=document_id).execute()
        content = document.get('body').get('content')
        
        current_red_phrase = ""
        for value in content:
            if 'paragraph' in value:
                elements = value.get('paragraph').get('elements')
                for elem in elements:
                    if 'textRun' in elem:
                        text_run = elem.get('textRun')
                        text_style = text_run.get('textStyle')
                        is_red = False
                        if text_style:
                            fg_color = text_style.get('foregroundColor')
                            if fg_color:
                                rgb = fg_color.get('color', {}).get('rgbColor', {})
                                red = rgb.get('red', 0) or 0
                                green = rgb.get('green', 0) or 0
                                blue = rgb.get('blue', 0) or 0
                                
                                if red > 0.5 and red > green * 1.5 and red > blue * 1.5:
                                    is_red = True
                        
                        if is_red:
                            current_red_phrase += text_run.get('content')
                        else:
                            if current_red_phrase:
                                phrases.append(current_red_phrase)
                                current_red_phrase = ""
                if current_red_phrase:
                    phrases.append(current_red_phrase)
                    current_red_phrase = ""

        cleaned_phrases = [p.replace('\n', ' ').strip() for p in phrases]
        return list(filter(None, cleaned_phrases))
    except Exception as e:
        print(f"Erro ao extrair texto vermelho do Google Doc: {e}")
        return []

def delete_from_drive(drive_service, file_id):
    """Deleta um arquivo do Google Drive para limpeza."""
    try:
        drive_service.files().delete(fileId=file_id, supportsAllDrives=True).execute()
    except Exception as e:
        print(f"Erro ao deletar arquivo do Drive: {e}")


# --- Funções de Processamento de Arquivos Locais (PDF com Diagnóstico) ---

def get_red_phrases_from_pdf(filepath):
    """
    Extrai texto que está na cor vermelha de um arquivo PDF.
    INCLUI CÓDIGO DE DIAGNÓSTICO PARA MOSTRAR CORES NO TERMINAL.
    """
    try:
        doc = fitz.open(filepath)
        red_phrases = []
        
        print("\n--- INICIANDO DIAGNÓSTICO DE CORES DO PDF ---\n")
        
        for i, page in enumerate(doc):
            print(f"--- Página {i+1} ---")
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            color_int = span["color"]
                            r, g, b = (color_int >> 16) & 0xFF, (color_int >> 8) & 0xFF, color_int & 0xFF
                            
                            print(f"[Cor Detetada RGB({r}, {g}, {b})] -> Texto: '{span['text']}'")
                            
                            if r > 120 and r > g * 1.5 and r > b * 1.5:
                                red_phrases.append(span["text"])
        
        print("\n--- FIM DO DIAGNÓSTICO ---\n")

        if not red_phrases:
            return []
        
        full_text = "".join(red_phrases).replace('\n', ' ').strip()
        return [full_text] if full_text else []

    except Exception as e:
        print(f"Erro ao ler PDF: {e}")
        return []

# --- Funções Auxiliares ---

def convert_doc_to_docx(filepath, output_dir):
    """Usa o LibreOffice para converter .doc em .docx."""
    try:
        subprocess.run(['libreoffice', '--headless', '--convert-to', 'docx', filepath, '--outdir', output_dir], check=True)
        new_name = os.path.splitext(os.path.basename(filepath))[0] + '.docx'
        return os.path.join(output_dir, new_name)
    except Exception as e:
        print(f"Erro ao converter .doc para .docx: {e}")
        return None

