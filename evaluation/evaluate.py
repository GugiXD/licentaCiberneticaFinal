import argparse
import pandas as pd
import numpy as np
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix, roc_auc_score, roc_curve
import matplotlib.pyplot as plt
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import torch

tokenizer = AutoTokenizer.from_pretrained("cardiffnlp/twitter-roberta-base-sentiment")
model = AutoModelForSequenceClassification.from_pretrained("cardiffnlp/twitter-roberta-base-sentiment")

id2label = {0: 'negative', 1: 'neutral', 2: 'positive'}
label2id = {v: k for k, v in id2label.items()}

def predict_sentiment(text):
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
    with torch.no_grad():
        outputs = model(**inputs)
        pred = torch.argmax(outputs.logits, dim=1).item()
    return id2label[pred]

def predict_sentiment_proba(text):
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
    with torch.no_grad():
        outputs = model(**inputs)
        probs = torch.nn.functional.softmax(outputs.logits, dim=1)
    return probs[0].tolist()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', help='Path to labeled CSV file')
    parser.add_argument('--text_col', default='text', help='Column name for tweet text')
    parser.add_argument('--label_col', default='label', help='Column name for true label')
    args = parser.parse_args()

    if not args.data:
        print("No arguments provided. Running on sample_test.csv with default columns.")
        args.data = 'sample_test.csv'
        args.text_col = 'text'
        args.label_col = 'label'

    df = pd.read_csv(args.data)
    print(f"Loaded {len(df)} rows from {args.data}")

    print("Predicting sentiment...")
    df['pred'] = df[args.text_col].astype(str).apply(predict_sentiment)
    
    print("Getting probability scores...")
    df['proba'] = df[args.text_col].astype(str).apply(predict_sentiment_proba)

    y_true = df[args.label_col].astype(str).tolist()
    y_pred = df['pred'].astype(str).tolist()
    labels = ['positive', 'negative']

    acc = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(y_true, y_pred, labels=labels, average='weighted')
    cm = confusion_matrix(y_true, y_pred, labels=labels)

    print(f"Accuracy: {acc:.4f}")
    print(f"Precision: {precision:.4f}")
    print(f"Recall: {recall:.4f}")
    print(f"F1 Score: {f1:.4f}")
    print("Confusion Matrix:")
    print(pd.DataFrame(cm, index=labels, columns=labels))

    from sklearn.preprocessing import label_binarize
    y_true_bin = label_binarize(y_true, classes=labels, sparse_output=False)
    
    y_proba = np.array(df['proba'].tolist())
    y_proba_positive = y_proba[:, 2] 
    y_proba_negative = y_proba[:, 0]  
    
    try:
        y_true_binary = (df[args.label_col] == 'positive').astype(int)
        
        roc_auc = roc_auc_score(y_true_binary, y_proba_positive)
        
        print(f"ROC-AUC: {roc_auc:.4f}")
    except Exception as e:
        print(f"ROC-AUC could not be computed: {e}")

    plt.figure(figsize=(6, 5))
    plt.imshow(cm, interpolation='nearest', cmap=plt.cm.Blues)
    plt.title('Confusion Matrix')
    plt.colorbar()
    tick_marks = np.arange(len(labels))
    plt.xticks(tick_marks, labels, rotation=45)
    plt.yticks(tick_marks, labels)
    plt.ylabel('True label')
    plt.xlabel('Predicted label')
    plt.tight_layout()
    plt.show()

if __name__ == '__main__':
    main() 