import { useState, useRef } from "react";
import "./App.css";

export default function App() {
  const [file, setFile] = useState(null);
  const [uploadStatus, setUploadStatus] = useState("");
  const [uploadedFileInfo, setUploadedFileInfo] = useState(null);
  const [translatedText, setTranslatedText] = useState("");
  const [isUploading, setIsUploading] = useState(false);
  const [audioUrl, setAudioUrl] = useState(null);
  const audioRef = useRef(null);

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    setFile(selectedFile);
    setUploadedFileInfo(
      selectedFile
        ? { name: selectedFile.name, size: (selectedFile.size / 1024).toFixed(2) }
        : null
    );
    setUploadStatus("");
    setTranslatedText("");
    setAudioUrl(null);
  };

  const handleUpload = async () => {
    if (!file) {
      alert("Please select a file to upload.");
      return;
    }
    setIsUploading(true);
    setUploadStatus("Uploading...");
    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch("http://localhost:5000/upload", {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`);
      }

      setUploadStatus("File uploaded successfully! Ready to translate.");
    } catch (error) {
      setUploadStatus("Upload failed: " + error.message);
    } finally {
      setIsUploading(false);
    }
  };

  const handleTranslate = async () => {
    if (!file) {
      alert("Please upload a file first.");
      return;
    }
    setUploadStatus("Translating...");
    setAudioUrl(null);
    try {
      const response = await fetch("http://localhost:5000/translate", {
        method: "POST",
        body: JSON.stringify({ filename: file.name }),
        headers: { "Content-Type": "application/json" },
      });

      if (!response.ok) {
        throw new Error(`Server error: ${response.status}`);
      }

      const data = await response.json();
      setTranslatedText(data.translated_text || "");
      setUploadStatus("Translation complete!");
    } catch (error) {
      setUploadStatus("Translation failed: " + error.message);
    }
  };

  // Request Telugu audio from backend and set audioUrl
  const handleGetTeluguAudio = async () => {
    if (!translatedText) {
      setUploadStatus("No translated text available to convert into audio.");
      return;
    }

    setUploadStatus("Generating Telugu audio...");

    try {
      const response = await fetch("http://localhost:5000/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: translatedText }),
      });

      if (!response.ok) {
        let errorMessage = `Audio generation failed (${response.status})`;
        try {
          const errorData = await response.json();
          if (errorData.error) errorMessage = errorData.error;
          if (errorData.details) errorMessage += ": " + errorData.details;
        } catch {
          // ignore parsing error
        }
        throw new Error(errorMessage);
      }

      const audioBlob = await response.blob();
      const url = URL.createObjectURL(audioBlob);
      setAudioUrl(url);
      setUploadStatus("Telugu audio is ready.");

      // Attempt to auto-play if allowed by the browser
      setTimeout(() => {
        if (audioRef.current) {
          audioRef.current.play().catch(() => {
            // autoplay might be blocked; user can still click play
          });
        }
      }, 100);
    } catch (error) {
      setUploadStatus("Unable to get audio: " + error.message);
    }
  };



  return (
    <div className="min-h-screen bg-gray-100 text-gray-800">
      <header className="bg-blue-700 text-white py-4 shadow">
        <div className="container mx-auto px-4">
          <h1 className="text-2xl font-bold">
            AI-Based Telugu Document Translator
          </h1>
        </div>
      </header>

      <main className="container mx-auto px-4 py-8">
        <section className="bg-white p-6 rounded shadow mb-8">
          <h2 className="text-xl font-semibold mb-4">Upload English Document</h2>
          <input
            type="file"
            accept=".txt,.pdf,.docx"
            onChange={handleFileChange}
            className="border p-2 w-full mb-4"
            disabled={isUploading}
          />
          {uploadedFileInfo && (
            <div className="mb-2 text-sm text-gray-700">
              <strong>File:</strong> {uploadedFileInfo.name} ({uploadedFileInfo.size} KB)
            </div>
          )}
          <div className="button-group">
            <button
              onClick={handleUpload}
              className="bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2 px-4 rounded"
              disabled={!file || isUploading}
            >
              {isUploading ? "Uploading..." : "Upload"}
            </button>
            <button
              onClick={handleTranslate}
              className="bg-green-600 hover:bg-green-700 text-white font-semibold py-2 px-4 rounded"
              disabled={!file || isUploading || uploadStatus !== "File uploaded successfully! Ready to translate."}
            >
              Translate
            </button>
          </div>
          <div className="mt-3 text-sm text-blue-700">{uploadStatus}</div>
        </section>

        <section className="bg-white p-6 rounded shadow mb-8">
          <h2 className="text-xl font-semibold mb-4">Translated Telugu Text</h2>
          <textarea
            className="w-full border p-2 h-80"
            readOnly
            value={translatedText}
            placeholder="Translated text will appear here..."
          ></textarea>
          <button
            onClick={handleGetTeluguAudio}
            className="bg-pink-600 hover:bg-pink-700 text-white font-semibold py-2 px-4 rounded mt-4"
            disabled={!translatedText}
          >
            🎵 Get Natural Telugu Audio
          </button>
          {audioUrl && (
            <div className="mt-4">
              <audio ref={audioRef} src={audioUrl} controls={true} />
            </div>
          )}
        </section>
      </main>

      <footer className="bg-gray-200 text-center py-4 text-sm">
        &copy; 2025 Project by 22ITPW-C02 | Vardhaman College of Engineering
      </footer>
    </div>
  );
}