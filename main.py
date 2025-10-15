from twikit import Client, TooManyRequests
import time
from datetime import datetime
from configparser import ConfigParser
from random import randint
import asyncio
import pandas as pd
import matplotlib
matplotlib.use('Agg')  
import matplotlib.pyplot as plt
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import os
import base64
import hashlib

tokenizer = AutoTokenizer.from_pretrained("cardiffnlp/twitter-roberta-base-sentiment")
model = AutoModelForSequenceClassification.from_pretrained("cardiffnlp/twitter-roberta-base-sentiment")

def get_sentiment_scores(text):
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
    
    with torch.no_grad():
        outputs = model(**inputs)
        scores = torch.nn.functional.softmax(outputs.logits, dim=1)
    
    scores = scores[0].tolist()
    return {
        'neg': scores[0],
        'neu': scores[1],
        'pos': scores[2],
        'compound': scores[2] - scores[0]  
    }

async def get_tweets(tweets, client, query, page='Latest'):
    if tweets is None:
        print(f'{datetime.now()} - Getting tweets...')
        tweets = await client.search_tweet(query, product=page)
    else:
        wait_time = randint(5, 10)
        print(f'{datetime.now()} - Getting next tweets after {wait_time} seconds ...')
        time.sleep(wait_time)
        tweets = await tweets.next()

    return tweets

async def main(query=None, min_tweets=20, page='Latest', session_id=None):
    if query is None:
        print("Warning: No query provided, using default query")
        query = 'badlands'
    print(f"Using search query: {query}")
    print(f"Minimum tweets: {min_tweets}")
    print(f"Page: {page}")
    
    cookie_file = f'cookies_{session_id}.json'
    retweet_graph_file = f'retweet_distribution_{session_id}.png'
    sentiment_graph_file = f'sentiment_distribution_{session_id}.png'
    dates_graph_file = f'tweet_dates_{session_id}.png'
    config_file = f'config_{session_id}.ini'

    config = ConfigParser()
    print(f"Reading config from: {config_file}")
    
    if not os.path.exists(config_file):
        raise FileNotFoundError(f"Config file not found at: {config_file}")
        
    config.read(config_file)
    
    if 'X' not in config:
        raise KeyError("Section 'X' not found in config file")
        
    print("Config sections found:", config.sections())
    
    username = config['X']['username']
    email = config['X']['email']
    password = config['X']['password']
    
    print(f"Loaded credentials for user: {username}")

    tweet_data_list = []

    client = Client(language='en-US')
    client.headers = {
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15'
    }
    
    if os.path.exists(cookie_file):
        try:
            client.load_cookies(cookie_file)
            print("Loaded existing cookies")
            try:
                test_tweets = await client.search_tweet("test", product='Latest')
                if test_tweets:
                    print("Existing session is valid")
                else:
                    raise Exception("No tweets returned")
            except Exception as e:
                print(f"Existing session is invalid: {e}")
                await client.login(auth_info_1=username, auth_info_2=email, password=password)
                client.save_cookies(cookie_file)
                print("Logged in and saved new cookies")
        except Exception as e:
            print(f"Error loading cookies: {e}")
            try:
                await client.login(auth_info_1=username, auth_info_2=email, password=password)
                client.save_cookies(cookie_file)
                print("Logged in and saved new cookies")
            except Exception as e:
                if "Verify your identity by entering the email address associated with your X account" in str(e):
   
                    await client.login(auth_info_1=username, auth_info_2=email, password=password, verification_email=email)
                    client.save_cookies(cookie_file)
                    print("Logged in with verification and saved new cookies")
                else:
                    raise e
    else:
        try:
            await client.login(auth_info_1=username, auth_info_2=email, password=password)
            client.save_cookies(cookie_file)
            print("Logged in and saved new cookies")
        except Exception as e:
            if "Verify your identity by entering the email address associated with your X account" in str(e):
         
                await client.login(auth_info_1=username, auth_info_2=email, password=password, verification_email=email)
                client.save_cookies(cookie_file)
                print("Logged in with verification and saved new cookies")
            else:
                raise e

    try:
        client.load_cookies(cookie_file)

        tweet_count = 0
        tweets = None

        while tweet_count < min_tweets:
            try:
                tweets = await get_tweets(tweets, client, query, page)
            except TooManyRequests as e:
                rate_limit_reset = datetime.fromtimestamp(e.rate_limit_reset)
                print(f'{datetime.now()} - Rate limit reached.')
                raise Exception(f'Rate limit reached. Please try again later. (Reset at {rate_limit_reset})')

            if not tweets:
                print(f'{datetime.now()} - No more tweets found')
                break

            for tweet in tweets:
                print(tweet)
                tweet_count += 1
                tweet_data = [tweet_count, tweet.user.name, tweet.text, tweet.created_at, tweet.retweet_count,
                            tweet.favorite_count]
                
                tweet_data_list.append(tweet_data)

                if tweet_count >= min_tweets:
                    break

            print(f'{datetime.now()} - Got {tweet_count} tweets')
            if tweet_count >= min_tweets:
                break

        print(f'{datetime.now()} - Done! Got {tweet_count} tweets found')

        if tweet_count == 0:
            stats = {
                'total_tweets': 0,
                'average_likes': 0,
                'average_retweets': 0,
                'date_range': {
                    'earliest': None,
                    'latest': None
                },
                'tweet_dates': []
            }
            sentiment_stats = {
                'average_sentiment': 0,
                'positive_tweets': 0,
                'negative_tweets': 0,
                'neutral_tweets': 0
            }
            return {
                'tweet_stats': stats,
                'sentiment_stats': sentiment_stats,
                'graphs': {
                    'retweet_distribution': '',
                    'sentiment_distribution': '',
                    'tweet_dates': ''
                }
            }

        df = pd.DataFrame(tweet_data_list, columns=['Tweet_count', 'Username', 'Text', 'Created At', 'Retweets', 'Likes'])

        def get_retweet_range(retweets):
            if retweets <= 100:
                return '0-100'
            elif retweets <= 500:
                return '101-500'
            elif retweets <= 1000:
                return '501-1000'
            elif retweets <= 5000:
                return '1001-5000'
            else:
                return '5000+'

        df['Retweet_Range'] = df['Retweets'].apply(get_retweet_range)
        
        plt.figure(figsize=(10, 5))
        retweet_counts = df['Retweet_Range'].value_counts().reindex(['0-100', '101-500', '501-1000', '1001-5000', '5000+'])
        ax = retweet_counts.plot(kind='bar',
                                title='Distribution of Retweets by Range',
                                figsize=(10, 5))
        ax.set_xlabel('Retweet Range')
        ax.set_ylabel('Number of Tweets')
        plt.xticks(rotation=45)
        plt.tight_layout()
        plt.style.use('ggplot')
        plt.savefig(retweet_graph_file)
        plt.close()

        sentiments = []
        for text in df['Text']:
            sentiment_scores = get_sentiment_scores(text)
            sentiments.append(sentiment_scores)
        
        sentiment_df = pd.DataFrame(sentiments)
        df = pd.concat([df, sentiment_df], axis=1)
        
        plt.figure(figsize=(10, 5))
        plt.hist(sentiment_df['compound'], bins=20)
        plt.title('Distribution of Sentiment Scores')
        plt.xlabel('Compound Sentiment Score')
        plt.ylabel('Count')
        plt.gca().yaxis.set_major_locator(plt.MaxNLocator(integer=True))
        plt.savefig(sentiment_graph_file)
        plt.close()

        plt.figure(figsize=(15, 6))  
        df['Created At'] = pd.to_datetime(df['Created At'])
        
        df['Date'] = df['Created At'].dt.date
        date_counts = df['Date'].value_counts().sort_index()
        
        date_labels = [date.strftime('%Y-%m-%d') for date in date_counts.index]
        
        bars = plt.bar(range(len(date_counts)), date_counts.values)
        plt.title('Tweet Posting Dates Distribution')
        plt.xlabel('Date')
        plt.ylabel('Number of Tweets')
        
        plt.xticks(range(len(date_counts)), date_labels, rotation=45, ha='right', fontsize=8)
        
        for bar in bars:
            height = bar.get_height()
            plt.text(bar.get_x() + bar.get_width()/2., height,
                    f'{int(height)}',
                    ha='center', va='bottom', fontsize=8)
        
        plt.gca().yaxis.set_major_locator(plt.MaxNLocator(integer=True))
        
        plt.tight_layout()
        
        plt.savefig(dates_graph_file, bbox_inches='tight', dpi=300)
        plt.close()

        tweet_dates_data = [
            {'date': date.strftime('%Y-%m-%d'), 'count': count}
            for date, count in date_counts.items()
        ]

        stats = {
            'total_tweets': len(df),
            'average_likes': df['Likes'].mean(),
            'average_retweets': df['Retweets'].mean(),
            'date_range': {
                'earliest': df['Created At'].min(),
                'latest': df['Created At'].max()
            },
            'tweet_dates': tweet_dates_data
        }
        
        sentiment_stats = {
            'average_sentiment': sentiment_df['compound'].mean(),
            'positive_tweets': len(sentiment_df[sentiment_df['compound'] > 0.05]),  
            'negative_tweets': len(sentiment_df[sentiment_df['compound'] < -0.05]),  
            'neutral_tweets': len(sentiment_df[(sentiment_df['compound'] >= -0.05) & (sentiment_df['compound'] <= 0.05)])
        }

        with open(retweet_graph_file, 'rb') as f:
            retweet_graph = base64.b64encode(f.read()).decode('utf-8')
        with open(sentiment_graph_file, 'rb') as f:
            sentiment_graph = base64.b64encode(f.read()).decode('utf-8')
        with open(dates_graph_file, 'rb') as f:
            dates_graph = base64.b64encode(f.read()).decode('utf-8')

        return {
            'tweet_stats': stats,
            'sentiment_stats': sentiment_stats,
            'graphs': {
                'retweet_distribution': retweet_graph,
                'sentiment_distribution': sentiment_graph,
                'tweet_dates': dates_graph
            }
        }

    finally:
        files_to_clean = [
            retweet_graph_file,
            sentiment_graph_file,
            dates_graph_file,
            config_file
        ]
        
        for file in files_to_clean:
            try:
                if os.path.exists(file):
                    os.remove(file)
                    print(f"Cleaned up file: {file}")
            except Exception as e:
                print(f"Error cleaning up file {file}: {e}")


if __name__ == "__main__":
    asyncio.run(main())