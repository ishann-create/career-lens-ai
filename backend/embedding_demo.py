from sentence_transformers import SentenceTransformer

# Load the pre-trained AI model
model = SentenceTransformer(
    "sentence-transformers/all-MiniLM-L6-v2",
    device="cpu"
)

# Sample resume sentence
text = "I am a Python developer experienced in FastAPI."

# Generate an embedding
embedding = model.encode(
    text,
    normalize_embeddings=True
)

print("Original Text:")
print(text)

print("\nEmbedding Dimensions:")
print(embedding.shape)

print("\nFirst 10 Numbers:")
print(embedding[:10])

print("\nData Type:")
print(type(embedding))