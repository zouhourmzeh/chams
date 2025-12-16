import cv2
import mediapipe as mp
import speech_recognition as sr
import pyttsx3
import time
import requests
import threading
import sys
import queue

# Initialisation du moteur vocal
engine = pyttsx3.init()
engine.setProperty('rate', 180)  # Augmenté pour parler plus vite

# Si tu veux une voix française sur Windows :
# Liste les voix disponibles avec ce bloc :
# for voice in engine.getProperty('voices'):
#     print(voice.id)
# Puis remplace ici par une voix FR trouvée
# engine.setProperty('voice', 'HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\Tokens\\TTS_French_Female')

# Queue pour les messages à dire (TTS dans un thread séparé)
tts_queue = queue.Queue()
tts_busy = threading.Lock()

def speak(text):
    """Ajoute le texte à la queue TTS (non-bloquant)"""
    tts_queue.put(text)

def tts_worker():
    """Thread worker pour la synthèse vocale"""
    while True:
        try:
            text = tts_queue.get(timeout=1)
            with tts_busy:
                engine.say(text)
                engine.runAndWait()
            tts_queue.task_done()
        except queue.Empty:
            continue
        except:
            continue

# Prompt système pour l'assistant mental (réponses courtes et utiles)
SYSTEM_PROMPT = """Tu es un assistant mental bienveillant. Tu dois être :
- Très concis : 2 à 3 phrases maximum (40-60 mots)
- Utile et pratique : conseils/action immédiate, pas de bla-bla
- Empathique mais direct, sans répétition
- Pas de diagnostic médical ; oriente vers un pro si besoin
- Langage simple, clair, accessible
Termine souvent par une question courte pour aider à avancer."""


def truncate_response(text, max_words=60):
    """Coupe la réponse si elle dépasse le seuil de mots."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip() + " ..."

# Fonction pour interroger Ollama via /api/generate (avec timeout)
def ask_ollama(user_message):
    try:
        # Construire le prompt complet avec le contexte système
        full_prompt = f"{SYSTEM_PROMPT}\n\nUtilisateur : {user_message}\n\nAssistant :"
        
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "mistral:instruct",  # Ou "llama3", etc.
                "prompt": full_prompt,
                "stream": False,
                "options": {
                    "num_predict": 90,  # Limiter encore la longueur de la réponse
                    "temperature": 0.7
                }
            },
            timeout=30  # Timeout de 30 secondes
        )
        if response.status_code == 200:
            raw = response.json()["response"].strip()
            return truncate_response(raw, max_words=60)
        else:
            print("Erreur Ollama:", response.text)
            return "Je suis désolé, je rencontre une difficulté technique. Pouvez-vous répéter votre question ?"
    except requests.Timeout:
        return "La réponse prend trop de temps. Pouvez-vous reformuler votre question ?"
    except Exception as e:
        print("Erreur de connexion à Ollama:", e)
        return "Je ne peux pas me connecter au système pour le moment. Assurez-vous qu'Ollama est lancé."

# Fonction pour lire l'entrée texte depuis la console
def read_text_input(input_queue):
    """Lit les entrées texte de manière non-bloquante"""
    while True:
        try:
            user_input = input()
            if user_input.strip():
                input_queue.put(('text', user_input.strip()))
        except EOFError:
            break
        except:
            break

# Fonction pour écouter en continu (mode vocal dans un thread)
def listen_continuous(vocal_queue, mode_vocal_flag):
    """Écoute en continu et envoie les résultats dans la queue"""
    recognizer = sr.Recognizer()
    recognizer.energy_threshold = 300  # Seuil d'énergie plus bas pour détecter plus rapidement
    recognizer.dynamic_energy_threshold = True
    recognizer.pause_threshold = 0.5  # Réduire le temps de pause nécessaire
    
    # Calibrer le microphone une seule fois au démarrage
    print("🔧 Calibration du microphone...")
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=1)
    print("✅ Microphone calibré")
    
    while True:
        if mode_vocal_flag[0]:  # Vérifier si le mode vocal est activé
            try:
                with sr.Microphone() as source:
                    # Réduire les timeouts pour une réponse plus rapide
                    audio = recognizer.listen(source, phrase_time_limit=5, timeout=0.5)
                try:
                    text = recognizer.recognize_google(audio, language='fr-FR', show_all=False)
                    if text:
                        print("🎤 Vous avez dit :", text)
                        vocal_queue.put(('vocal', text))
                except sr.UnknownValueError:
                    pass  # Pas de parole détectée, continuer
                except sr.RequestError:
                    print("Erreur de reconnaissance vocale.")
                    time.sleep(0.5)
            except sr.WaitTimeoutError:
                pass  # Timeout, continuer à écouter
            except Exception as e:
                print(f"Erreur microphone: {e}")
                time.sleep(0.5)
        else:
            time.sleep(0.3)  # Si mode vocal désactivé, attendre un peu

# Initialisation de la détection de visage
mp_face = mp.solutions.face_detection
face_detection = mp_face.FaceDetection(model_selection=0, min_detection_confidence=0.5)  # Réduit pour plus de rapidité

# Webcam avec résolution réduite pour plus de performance
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)  # Réduire la résolution
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
cap.set(cv2.CAP_PROP_FPS, 15)  # Réduire les FPS

chatbot_actif = False
derniere_detection = time.time()
mode_vocal = True  # Par défaut, mode vocal activé

# Queues pour les messages texte et vocal
input_queue = queue.Queue()
mode_vocal_flag = [True]  # Utiliser une liste pour permettre la modification depuis d'autres threads

# Thread pour la synthèse vocale
tts_thread = threading.Thread(target=tts_worker, daemon=True)
tts_thread.start()

# Thread pour lire les entrées texte
text_thread = threading.Thread(target=read_text_input, args=(input_queue,), daemon=True)
text_thread.start()

# Thread pour écouter en continu (mode vocal)
vocal_thread = threading.Thread(target=listen_continuous, args=(input_queue, mode_vocal_flag), daemon=True)
vocal_thread.start()

print("=" * 60)
print("🤗 ASSISTANT MENTAL - Prêt à vous écouter")
print("=" * 60)
print("⚠️  Important : Cet assistant ne remplace pas un professionnel de santé mentale.")
print("   En cas d'urgence, contactez le 3114 (numéro national de prévention du suicide)")
print("   ou composez le 15 (SAMU).")
print("=" * 60)
print("\n📝 MODES DISPONIBLES :")
print("   - Mode vocal : Parlez naturellement (activé par défaut)")
print("   - Mode texte : Tapez votre message dans la console")
print("\n⌨️  RACCOURCIS CLAVIER :")
print("   - 'v' : Activer/désactiver le mode vocal")
print("   - 'q' : Quitter")
print("=" * 60)
print("\n💬 Vous pouvez maintenant taper votre message ou parler...\n")

# Variables pour optimiser le traitement vidéo
frame_skip = 0
frame_skip_count = 2  # Traiter 1 frame sur 2 pour plus de performance

while True:
    success, frame = cap.read()
    if not success:
        break

    # Traiter seulement une frame sur N pour améliorer les performances
    frame_skip += 1
    if frame_skip % frame_skip_count == 0:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = face_detection.process(rgb)

        if results.detections:
            derniere_detection = time.time()
            if not chatbot_actif:
                print("👀 Visage détecté. Activation de l'assistant mental.")
                speak("Bonjour. Je suis votre assistant mental. Je suis là pour vous écouter et vous soutenir. Comment vous sentez-vous aujourd'hui ?")
                chatbot_actif = True
        else:
            if time.time() - derniere_detection > 5:
                if chatbot_actif:
                    print("Aucun visage. Mise en veille.")
                    speak("Prenez soin de vous. Je serai là si vous avez besoin de parler à nouveau.")
                    chatbot_actif = False

    # Vérifier les entrées (texte ou vocal) de manière non-bloquante
    try:
        message_type, message = input_queue.get_nowait()
        if message:
            if not chatbot_actif:
                print("👀 Activation de l'assistant mental.")
                chatbot_actif = True
            
            if message_type == 'text':
                print(f"📝 Vous avez écrit : {message}")
            elif message_type == 'vocal':
                print(f"🎤 Vous avez dit : {message}")
            
            print("💭 Réflexion en cours...")
            reponse = ask_ollama(message)
            print(f"🤗 Assistant : {reponse}")
            speak(reponse)
    except queue.Empty:
        pass

    # Gestion des touches clavier
    key = cv2.waitKey(1) & 0xFF
    if key == ord('q'):
        break
    elif key == ord('v'):
        mode_vocal = not mode_vocal
        mode_vocal_flag[0] = mode_vocal  # Mettre à jour le flag pour le thread vocal
        status = "activé" if mode_vocal else "désactivé"
        print(f"\n🎤 Mode vocal {status}")
        if mode_vocal:
            speak("Mode vocal activé")
        else:
            speak("Mode vocal désactivé")
    
    # Afficher le statut sur la fenêtre vidéo (seulement si frame traitée)
    if frame_skip % frame_skip_count == 0:
        status_text = "Vocal: ON" if mode_vocal else "Vocal: OFF"
        cv2.putText(frame, status_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.putText(frame, "Appuyez sur 'v' pour vocal, 'q' pour quitter", (10, frame.shape[0] - 10), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    
    cv2.imshow("Assistant Mental - Mode vocal: " + ("ON" if mode_vocal else "OFF"), frame)

cap.release()
cv2.destroyAllWindows()
