import speech_recognition as sr
from speech import listen, microphone_lock, speak
from tools import execute
from brain import think
import time

recognizer = sr.Recognizer()
mic = sr.Microphone()
wake_words = {"hi", "hello", "radhimaa"}

def listen_wake_word():

    with microphone_lock, mic as source:
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        audio = recognizer.listen(source)

    try:
        text = recognizer.recognize_google(audio).lower()
        print("Wake heard:", text)
        return text
    except:
        return None


def run_dhurva():

    print("Radhimaa ready. Say 'Hey Radhimaa'...")

    while True:

        # 💤 WAIT MODE
        print("Waiting for wake word...")
        text = listen_wake_word()

        if text and set(text.split()) & wake_words:

            print("Wake word detected!")
            speak("Yes?")

            # 🎤 ACTIVE MODE
            command = listen()

            if not command:
                continue

            command = command.lower()
            print("Command received.")

            result = execute(command)

            if result:
                speak(result)
            else:
                reply = think(command)
                speak(reply)

        time.sleep(0.5)


if __name__ == "__main__":
    run_dhurva()